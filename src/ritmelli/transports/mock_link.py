"""In --mock, POST link/pass gives a single use of link/live on any port.
A page sends {"type": "hello", "protocol": 1, "pass": "mock-1"} and then its commands,
as {"type": "command", "id": "7", "name": "skip", "args": {}}. Only it hears the reply,
{"type": "reply", "id": "7", "ok": true, "rev": 4, "data": ...}, or ok false and error.
It hears caps, status and each state in order. A full outbox disconnects that page.
A beat comes every BEAT. The age is the seconds since the song, the status or the anchor
last changed, also across away and back, or null before the first change.

The link refuses with link.not_allowed, link.host_away or link.no_session, the key as
the text, {"detail": "no answer"} as params and, while the status is not on, rev -1.
POST link/api/command/<name>, on any port, plays the other end for every page: away says
host_away and leave says no_session, with no state until back says on, and drop closes
each socket with 1001, or 1006 once a page that stopped reading filled its buffers, and
lets a new pass in.

Unlike the hosted service, the mock keeps all tracks and their original references.
It never says link.slow_down, cuts nothing from data or from an error of the app, and
sends a state at each change of the app. There, a state with the rev of a reply may
never come, and wrong args get link.not_allowed, not the error of the app. There, the
age goes on only while the song plays, does not start again when a playing song waits
for its stream, and can be null again after host_away or no_session.
"""

import asyncio
import json
import uuid
import weakref
from collections.abc import Collection
from contextlib import ExitStack, suppress
from itertools import count

from aiohttp import WSCloseCode, WSMessage, WSMsgType, web

from ritmelli.features.mix.state import MixState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Constant, Message, Role
from ritmelli.kernel.codec import Json, encode
from ritmelli.kernel.keeper import Keeper, Reply, Snapshot

HELLO = Constant(5, "s", why="A page says hello, or answers a close, in far less.")
STOP = Constant(0.5, "s", why="A page that reads takes the close in far less.")
BACKLOG = Constant(64, "messages", why="Half a second of volume commands at 60 Hz.")
BEAT = Constant(20, "s", why="A page gives up on a socket after 45 s of silence.")
MAX_BYTES = 4096
INVALID = 4400
NOT_KNOWN = 4401
OTHER_PROTOCOL = 4426
COMMANDS = "pause resume skip previous volume play_queued remove move request".split()
CAPS: Json = {"type": "caps", "role": Role.REMOTE.value, "commands": [*COMMANDS]}
STATUS = {"away": "host_away", "leave": "no_session", "back": "on"}
TRACK = ("ref", "title", "duration", "channel", "thumb", "tempo", "video", "similar")
ENTRY = (*TRACK, "qid", "album_title", "album_artist")

type Outbox = asyncio.Queue[str]


def _kept(whole: object, names: tuple[str, ...], /) -> dict[str, object]:
    return {name: getattr(whole, name) for name in names}


def _state(now: Snapshot, age: float | None, /) -> str:
    playback = now.state[PlaybackState]
    shown = {
        "playback": {
            "track": playback.track and _kept(playback.track, TRACK),
            "status": playback.status,
            "anchor": playback.anchor,
        },
        "queue": {"items": [_kept(e, ENTRY) for e in now.state[QueueState].items]},
        "mix": {"volume": now.state[MixState].volume},
    }
    return encode({"type": "state", "rev": now.rev, "state": shown, "age": age})


def _deck(now: Snapshot, /) -> tuple[object, ...]:
    playback = now.state[PlaybackState]
    song = playback.track and playback.track.ref.partition(":")[2]
    return song, playback.status, playback.anchor


def _reply(asked: str, reply: Reply, /) -> str:
    ok = reply.error is None
    said = {"data": reply.result} if ok else {"error": reply.error}
    return encode({"type": "reply", "id": asked, "ok": ok, "rev": reply.rev, **said})


def _read(message: WSMessage, /) -> Json:
    said = None
    if message.type is WSMsgType.TEXT and len(message.data.encode()) <= MAX_BYTES:
        with suppress(ValueError, RecursionError):
            said = json.loads(message.data, parse_constant=int)
    return said


async def _sent(socket: web.WebSocketResponse, outbox: Outbox, /) -> None:
    due = asyncio.get_running_loop().time() + BEAT
    with suppress(ConnectionError):
        while True:
            try:
                async with asyncio.timeout_at(due):
                    text = await outbox.get()
            except TimeoutError:
                due += BEAT
                text = encode({"type": "beat"})
            if not text:
                break
            await socket.send_str(text)


class PageLink:
    def __init__(self, keeper: Keeper, /) -> None:
        self._keeper = keeper
        self._loop = asyncio.get_running_loop()
        self._numbers = count(1)
        self._passes: set[str] = set()
        self._pages = weakref.WeakKeyDictionary[web.WebSocketResponse, web.Request]()
        self._outboxes: dict[Outbox, web.Request] = {}
        self._status = "on"
        self._since: float | None = None
        self._listening = ExitStack()
        self._listening.callback(keeper.subscribe(self._changed))
        self._now = keeper.snapshot()
        self._stopped = 0

    def join(self, made: web.Application, /) -> None:
        made.router.add_post("/link/pass", self._give)
        made.router.add_get("/link/live", self._live)
        played = "/link/api/command/{name:away|leave|back|drop}"
        made.router.add_post(played, self._play)
        made.on_shutdown.append(self._end)

    def _changed(self, now: Snapshot, /) -> None:
        self._loop.call_soon_threadsafe(self._hear, now)

    def _hear(self, now: Snapshot, /) -> None:
        if _deck(now) != _deck(self._now):
            self._since = self._loop.time()
        self._now = now
        self._show(self._outboxes)

    def _show(self, outboxes: Collection[Outbox], /) -> None:
        if outboxes and self._status == "on":
            age = None if self._since is None else self._loop.time() - self._since
            self._tell(outboxes, _state(self._now, age))

    def _say(self, outboxes: Collection[Outbox], /) -> None:
        self._tell(outboxes, encode({"type": "status", "is": self._status}))
        self._show(outboxes)

    def _tell(self, outboxes: Collection[Outbox], text: str, /) -> None:
        for outbox in outboxes:
            if page := self._outboxes.get(outbox):
                if outbox.qsize() < BACKLOG:
                    outbox.put_nowait(text)
                elif transport := page.transport:
                    transport.abort()

    async def _give(self, _: web.Request, /) -> web.Response:
        given = f"mock-{next(self._numbers)}"
        self._passes.add(given)
        return web.json_response({"pass": given})

    async def _live(self, request: web.Request, /) -> web.WebSocketResponse:
        limit = STOP if self._stopped else HELLO
        socket = web.WebSocketResponse(timeout=limit, max_msg_size=0)
        await socket.prepare(request)
        self._pages[socket] = request
        await socket.close(code=self._stopped or await self._greeted(socket))
        return socket

    async def _greeted(self, socket: web.WebSocketResponse, /) -> int:
        try:
            async with asyncio.timeout(HELLO):
                hello = _read(await socket.receive())
        except TimeoutError:
            return NOT_KNOWN
        match hello:
            case {"protocol": bool()}:
                return INVALID
            case {"type": "hello", "protocol": int(other)} if other != 1:
                return OTHER_PROTOCOL
            case {"type": "hello", "protocol": int(), "pass": str(given)}:
                if given not in self._passes:
                    return NOT_KNOWN
                self._passes.remove(given)
                return await self._served(socket)
            case _:
                return INVALID

    async def _served(self, socket: web.WebSocketResponse, /) -> int:
        outbox = asyncio.Queue[str]()
        outbox.put_nowait(encode(CAPS))
        self._outboxes[outbox] = self._pages[socket]
        self._say([outbox])
        sender = asyncio.create_task(_sent(socket, outbox))
        try:
            while True:
                match _read(await socket.receive()):
                    case {
                        "type": "command",
                        "id": str(id_),
                        "name": str(name),
                        "args": dict(args),
                    }:
                        self._ask(outbox, id_, name, args)
                    case _:
                        break
        finally:
            del self._outboxes[outbox]
            outbox.put_nowait("")
        await asyncio.wait([sender])
        return INVALID

    def _ask(
        self, outbox: Outbox, id_: str, name: str, args: dict[str, Json], /
    ) -> None:
        if name in COMMANDS and self._status == "on":
            reply = self._keeper.submit(name, args, Role.REMOTE, uuid.uuid4().hex)
            asyncio.wrap_future(reply).add_done_callback(
                lambda done: self._tell([outbox], _reply(id_, done.result()))
            )
        else:
            rev = self._now.rev if self._status == "on" else -1
            key = f"link.{self._status if name in COMMANDS else 'not_allowed'}"
            error = Message(key, {"detail": "no answer"}, key)
            self._tell([outbox], _reply(id_, Reply(rev, None, error)))

    async def _play(self, request: web.Request, /) -> web.Response:
        name = request.match_info["name"]
        if name == "drop":
            await self._drop()
        elif STATUS[name] != self._status:
            self._status = STATUS[name]
            self._say(self._outboxes)
        return web.Response()

    async def _end(self, _: web.Application, /) -> None:
        self._stopped = WSCloseCode.GOING_AWAY
        self._listening.close()
        await self._drop()

    async def _drop(self) -> None:
        pages = dict(self._pages)
        gone = WSCloseCode.GOING_AWAY
        with suppress(TimeoutError):
            async with asyncio.timeout(STOP):
                await asyncio.gather(*(s.close(code=gone) for s in pages))
        for transport in [r.transport for r in pages.values() if r.transport]:
            transport.abort()
