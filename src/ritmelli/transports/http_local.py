import asyncio
import json
import os
import secrets
import time
import socket
import time
import weakref
from asyncio import sleep
from collections.abc import Awaitable, Callable, Container
from concurrent.futures import Future
from contextlib import suppress
from dataclasses import asdict, dataclass
from functools import partial
from typing import Any

from aiohttp import web
from aiohttp.typedefs import Handler, Middleware

from ritmelli import diagnostics
from ritmelli.audio.core.meters import Meter
from ritmelli.audio.run import meter
from ritmelli.diagnostics import steps
from ritmelli.kernel import Constant, Role
from ritmelli.kernel.codec import Json, encode
from ritmelli.kernel.keeper import Keeper, Reply, Snapshot
from ritmelli.kernel.message import Message, message
from ritmelli.kernel.reply import Replies
from ritmelli.kernel.state import State, visible
from ritmelli.transports.contract import caps
from ritmelli.transports.page_fault import LONGEST_BODY, PageFaults
from ritmelli.transports.screen import routes, unstored

REMOTE = "X-Ritmelli-Remote"
REQUEST_ID = "X-Ritmelli-Id"
COOKIE = "ritmelli_celular"
CHROME_KEEPS_A_COOKIE = 400 * 86400
TICK = 1 / 15
UNSENT = Constant(
    16_384,
    "bytes",
    why="Left alone, the system queues megabytes of old states for a phone on a slow"
    " network, and the files of the page wait behind them.",
)
METERED = (Role.PC, Role.PHONE)
READS = ("GET", "HEAD", "OPTIONS")
STATUS = {
    "kernel.bad_body": 400,
    "kernel.bad_argument": 400,
    "kernel.bad_token": 401,
    "kernel.not_allowed": 403,
    "kernel.unknown_command": 404,
    "kernel.effect_failed": 500,
    "kernel.defect": 500,
    "kernel.not_implemented": 501,
    "kernel.timeout": 504,
}
REFUSED = 409
NOT_FROM_APPLY = frozenset(
    "kernel.unknown_command kernel.not_allowed kernel.not_implemented"
    " kernel.bad_argument kernel.timeout kernel.superseded".split()
)
ROLE = web.RequestKey("role", Role)
PHONE = web.RequestKey("phone", str)

type RoleOf = Callable[[web.Request], Role]
type Online = Callable[[str | None], Callable[[], None]]
type MeterOf = Callable[[], Meter | None]
type ReplyTo = Callable[[web.Request, dict[str, Json], float], Awaitable[web.Response]]
type Kept = tuple[object, str]
type KeptSlice = tuple[object, str, dict[str, Kept]]


def _sample(read: MeterOf | None, /) -> Meter | None:
    return meter() if read is None else read()


class Newest:
    def __init__(
        self, loop: asyncio.AbstractEventLoop, sampled: MeterOf | None = None, /
    ) -> None:
        self._loop = loop
        self._sampled = sampled
        self._ready = asyncio.Event()
        self._now = Snapshot(-1, State())
        self._meter: Meter | None = None
        self._open = True

    def put(self, now: Snapshot, /) -> None:
        self._loop.call_soon_threadsafe(self._keep, now)

    def sample(self) -> None:
        self._meter = _sample(self._sampled)
        self._ready.set()

    def sampled(self) -> Meter | None:
        now, self._meter = self._meter, None
        return now

    def end(self) -> None:
        self._open = False
        self._ready.set()

    def _keep(self, now: Snapshot) -> None:
        if now.rev > self._now.rev:
            self._now = now
            self._ready.set()

    async def take(self) -> Snapshot | None:
        await self._ready.wait()
        self._ready.clear()
        return self._now if self._open else None


def _replied(rev: int, result: object, error: Message | None) -> web.Response:
    if error is None:
        status, said = 200, {"ok": True, "rev": rev, "data": result}
    else:
        status = STATUS.get(error.key, REFUSED)
        said = {"ok": False, "rev": rev, "error": error}
    return web.json_response(said, status=status, dumps=encode)


def _keyed(response: web.StreamResponse, key: str, /) -> None:
    response.set_cookie(
        COOKIE,
        key,
        max_age=CHROME_KEEPS_A_COOKIE,
        path="/",
        httponly=True,
        samesite="Strict",
    )


def _paired(reply: Reply, /) -> web.Response:
    if reply.result is None:
        return _replied(*reply)
    said = asdict(reply.result)
    key = said.pop("key")
    response = _replied(reply.rev, said, None)
    _keyed(response, key)
    return response


def _refused(keeper: Keeper, key: str, /) -> web.Response:
    return _replied(keeper.snapshot().rev, None, message("ritmelli.kernel", key))


@dataclass
class Replied:
    """A request that got its reply. Sent again by the remote with the same id, it is
    still the same request: one name, one wait, and its refusal told once."""

    name: str
    waited: float
    told: bool = False


def _reply_to(keeper: Keeper, contract: dict[str, Any], /) -> ReplyTo:
    """`firsts` reads the ids in the order the keeper reads them, so it knows a request
    sent again for as long as the keeper gives it the reply of the first."""
    firsts = Replies[Replied]()

    async def reply_to(
        request: web.Request, args: dict[str, Json], began: float
    ) -> web.Response:
        name, role = request.match_info["name"], request[ROLE]
        known = name if name in contract["commands"] else "?"
        request_id = request.headers.get(REQUEST_ID, "")
        given = keeper.submit(name, args, role, request_id)
        end: Future[Replied] = Future()

        def ends(_: Future[Reply], /) -> None:
            end.set_result(Replied(known, time.perf_counter() - began))

        if not firsts.joined(role, request_id, end):
            given.add_done_callback(ends)
        reply = await asyncio.wrap_future(given)
        first = end.result()
        key = reply.error and reply.error.key
        if key in NOT_FROM_APPLY and not first.told:
            first.told = True
            steps.recent.refuse(first.name, role, key, first.waited)
            if key == "kernel.timeout":
                diagnostics.reason("command.timed_out", waited_seconds=first.waited)
        return _paired(reply) if name == "pair" else _replied(*reply)

    return reply_to


async def _fault(faults: PageFaults, request: web.Request, /) -> web.Response:
    if (size := request.content_length) is None or size <= LONGEST_BODY:
        capped = request.clone(client_max_size=LONGEST_BODY)
        with suppress(web.HTTPRequestEntityTooLarge, web.RequestPayloadError):
            body = await capped.read()
            diagnostics.passed("screen", faults.take(body, request[ROLE]))
    return web.Response(status=204)


def _event(name: str, text: str, /) -> bytes:
    return f"event: {name}\ndata: {text}\n\n".encode()


def _caps(contract: dict[str, Any], role: Role, run: str, /) -> bytes:
    can = {"role": role.value, "commands": caps(contract, role), "run": run}
    return _event("caps", encode(can))


def _field(kept: Kept | None, name: str, value: object, /) -> Kept:
    if kept is not None and kept[0] is value:
        return kept
    return value, encode({name: value})[1:-1]


def _part(kept: KeptSlice | None, part: object, role: Role, /) -> KeptSlice:
    if kept is not None and kept[0] is part:
        return kept
    old = {} if kept is None else kept[2]
    ((feature, shown),) = visible(State().put(part), role).items()
    texts = {name: _field(old.get(name), name, value) for name, value in shown.items()}
    joined = ", ".join(text for _, text in texts.values())
    return part, f"{json.dumps(feature)}: {{{joined}}}", texts


class Encoded:
    def __init__(self) -> None:
        self._parts: dict[Role, dict[type[object], KeptSlice]] = {}
        self._events: dict[Role, tuple[Snapshot, bytes]] = {}

    def state(self, now: Snapshot, role: Role, /) -> bytes:
        last = self._events.get(role)
        if last is not None and last[0] is now:
            return last[1]
        kept = self._parts.get(role, {})
        parts = {
            kind: _part(kept.get(kind), part, role)
            for kind, part in now.state.slices.items()
        }
        self._parts[role] = parts
        texts = ", ".join(text for _, text, _ in parts.values())
        made = _event("state", f'{{"rev": {now.rev}, "state": {{{texts}}}}}')
        self._events[role] = now, made
        return made


async def _stream(
    request: web.Request,
    response: web.StreamResponse,
    newest: Newest,
    role_of: RoleOf,
    encoded: Encoded,
) -> None:
    role = request[ROLE]
    written: Snapshot | None = None
    if role is Role.PHONE:
        request.get_extra_info("socket").setsockopt(
            socket.SOL_SOCKET, socket.SO_SNDBUF, int(UNSENT)
        )
    while now := await newest.take():
        if role_of(request) is not role:
            await response.write(_event("disconnected", encode({})))
            return
        if now is not written:
            written = now
            await response.write(encoded.state(now, role))
        if (fresh := newest.sampled()) is not None:
            await response.write(_event("meter", encode(fresh)))


async def _ticks(newest: Newest, /) -> None:
    while True:
        await sleep(TICK)
        newest.sample()


async def _metered(newest: Newest, stream: Awaitable[None], /) -> None:
    ticks = asyncio.create_task(_ticks(newest))
    try:
        await stream
    finally:
        ticks.cancel()


def _guard(keeper: Keeper, role_of: RoleOf, hosts: Container[str], /) -> Middleware:
    @web.middleware
    async def guard(request: web.Request, handler: Handler) -> web.StreamResponse:
        if request.host not in hosts:
            return web.Response(status=403, text="host not allowed")
        origin = request.headers.get("Origin")
        if request.method not in READS and origin:
            if origin.split("://", 1)[-1] not in hosts:
                return web.Response(status=403, text="origin not allowed")
        role = role_of(request)
        if REMOTE in request.headers and role is not Role.REMOTE:
            return _refused(keeper, "kernel.bad_token")
        request[ROLE] = role
        return await handler(request)

    return guard


def app(
    keeper: Keeper,
    contract: dict[str, Any],
    role_of: RoleOf,
    hosts: Container[str],
    online: Online,
    sampled: MeterOf | None = None,
    /,
) -> web.Application:
    readers: weakref.WeakSet[Newest] = weakref.WeakSet()
    encoded = Encoded()
    reply_to = _reply_to(keeper, contract)
    run = secrets.token_hex()

    async def command(request: web.Request) -> web.Response:
        began = time.perf_counter()
        try:
            args: Json = json.loads(await request.text() or "{}")
        except ValueError:
            return _refused(keeper, "kernel.bad_body")
        if not isinstance(args, dict):
            return _refused(keeper, "kernel.bad_body")
        return await reply_to(request, args, began)

    async def served(request: web.Request) -> web.Response:
        if os.environ.get("PROOF_REQUEST") and "hold" in request.query:
            time.sleep(30)
        return web.json_response(contract)

    async def events(request: web.Request) -> web.StreamResponse:
        role, newest = request[ROLE], Newest(asyncio.get_running_loop(), sampled)
        readers.add(newest)
        cancel = keeper.subscribe(newest.put)
        newest.put(keeper.snapshot())
        response = web.StreamResponse(headers={"Content-Type": "text/event-stream"})
        if PHONE in request:
            _keyed(response, request.cookies[COOKIE])
        offline = online(request.get(PHONE))
        try:
            with suppress(ConnectionResetError):
                await response.prepare(request)
                await response.write(_caps(contract, role, run))
                streamed = _stream(request, response, newest, role_of, encoded)
                await (
                    _metered(newest, streamed)
                    if role in METERED and _sample(sampled) is not None
                    else streamed
                )
        finally:
            cancel()
            offline()
        return response

    async def stopped(_: web.Application) -> None:
        for each in readers:
            each.end()

    made = web.Application(
        middlewares=[_guard(keeper, role_of, hosts)],
        handler_args={"handler_cancellation": True},
    )
    made.router.add_post("/api/command/{name}", command)
    made.router.add_get("/api/contract", served)
    made.router.add_get("/api/events", events)
    made.add_routes(
        [*routes(contract), web.post("/api/fault", partial(_fault, PageFaults()))]
    )
    made.on_response_prepare.append(unstored)
    made.on_shutdown.append(stopped)
    return made
