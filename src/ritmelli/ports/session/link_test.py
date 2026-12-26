import asyncio
import json
import logging
from collections.abc import Awaitable, Callable, Iterator
from contextlib import suppress
from functools import partial
from operator import methodcaller
from socket import SHUT_RDWR

import pytest
from aiohttp import ClientHandlerType, ClientRequest, ClientResponse, ClientSession, web
from aiohttp.test_utils import RawTestServer

from ritmelli.ports.session import cut, link
from ritmelli.ports.session.from_server import Refused
from ritmelli.ports.session.from_server_test import MIXED
from ritmelli.ports.session.relay_test import FROM_PC, FROM_SERVER, LIMITS, LINK, Relay

type Frame = str | float | Callable[[asyncio.Transport], object]
type New = Callable[[str], link.Link]
type Printed = pytest.CaptureFixture[str]
type Logged = pytest.LogCaptureFixture

WELCOME = json.dumps(FROM_SERVER["welcome"])
LATER = '{"type": "later"}'
PING = b"\x89\x00"
raw = partial(methodcaller, "write")


@pytest.fixture(autouse=True)
def untold(capfd: Printed, caplog: Logged, recorded: object) -> Iterator[None]:
    for library in ("aiohttp", "asyncio"):
        caplog.set_level(logging.WARNING, library)
    caplog.set_level(logging.NOTSET)
    yield
    assert [*capfd.readouterr(), *caplog.get_records("call"), recorded] == ["", "", []]


class Scripted(RawTestServer):
    """Says each text, waits the seconds or acts on the wire, after the hello unless the
    first is an act. A status but 101 is all it says."""

    def __init__(self, *frames: Frame, status: int = 101, packs: bool = True) -> None:
        super().__init__(self.served)
        self.frames, self.status, self.packs = frames, status, packs
        self.late = 0.0
        self.wires: list[asyncio.Transport] = []
        self.codes: list[int | None] = []

    async def served(self, request: web.BaseRequest) -> web.StreamResponse:
        await asyncio.sleep(self.late)
        wire = request.transport
        if self.status != 101 or request.path_qs != LINK or not wire:
            return web.Response(status=self.status, headers={"Location": "/there"})
        socket = web.WebSocketResponse(compress=self.packs)
        await socket.prepare(request)
        if not callable([*self.frames, None][0]):
            await socket.receive()
        self.wires.append(wire)
        for frame in self.frames:
            if callable(frame):
                frame(wire)
            elif isinstance(frame, str):
                await socket.send_str(frame)
            else:
                await asyncio.sleep(frame)
        async for _ in socket:
            pass
        self.codes.append(socket.close_code)
        return socket


async def tls_kept(asked: ClientRequest, send: ClientHandlerType) -> ClientResponse:
    assert asked.ssl is True
    return await send(asked)


def use(relay: RawTestServer | Relay, used: Callable[[New], Awaitable[None]]) -> None:
    async def served() -> None:
        async with relay, ClientSession(middlewares=(tls_kept,)) as session:
            await used(lambda app: link.Link(str(relay.make_url("")), app, session))

    asyncio.run(served())


def told(
    *frames: Frame, status: int = 101, packs: bool = True, last: bytes = b""
) -> list[object]:
    """What the link reads, how it ends, and the code the relay sees. After a last the
    relay is gone, and the PC reads only once it could not say a thing."""
    heard: list[object] = []

    def leave(wire: asyncio.Transport) -> None:
        wire.write(last)
        wire.get_extra_info("socket").shutdown(SHUT_RDWR)

    async def used(new: New) -> None:
        try:
            heard.append(await (one := new("1.2.0")).open(invite="A", resume=None))
            if last:
                asyncio.get_running_loop().call_soon(leave, relay.wires[0])
            with suppress(OSError):
                while last:
                    await asyncio.gather(one.say(LATER), one.say(LATER))
            heard.extend([each async for each in one.messages()])
            await one.close(1000)
            heard.append("end")
        except Refused as over:
            heard.append(f"{over.reason}{over.__cause__ or over.__context__ or ''}")
        except OSError:
            heard.append("drop")

    use(relay := Scripted(*frames or [leave], status=status, packs=packs), used)
    return heard + relay.codes


def test_what_the_pc_says_reaches_the_relay_as_the_file_has_it() -> None:
    invited, again, *said, stopped, left = FROM_PC.values()
    later = again | {"app": "1.10.0-beta+2", "resume": ""}
    mixed = [(invited | {"invite": MIXED}, left), (again | {"resume": MIXED}, stopped)]
    whole = LATER.ljust(int(cut.TEXT_MESSAGE_BYTES))

    async def used(new: New) -> None:
        for hello, end in (invited, stopped), (again, left), (later, left), *mixed:
            relay.live = {[*hello.items()][-1]: ""}
            one = new(hello["app"])
            invite = hello.get("invite", invited["invite"])
            await one.open(invite=invite, resume=hello.get("resume"))
            socket = relay.open[-1][0]
            for each in (*said, *map(json.dumps, said), whole):
                await one.say(each)
            await anext(heard := one.messages())
            both = one.say(LATER), one.end(end["reason"])
            ended = await asyncio.gather(anext(heard), *both, return_exceptions=True)
            assert [isinstance(each, OSError) for each in ended] == [True, True, False]
            assert (socket.compress, socket.close_code) == (15, 1000)
            assert relay.messages == [hello, *said, *said, json.loads(LATER), end]
            relay.messages.clear()

    use(relay := Relay(), used)
    assert link.HEARTBEAT_S == LIMITS["heartbeat_s"]
    assert cut.TEXT_MESSAGE_BYTES == LIMITS["text_message_bytes"]


def test_each_wait_for_a_silent_relay_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    at = 0.0
    pause = methodcaller("pause_reading")
    flood = "x" * 2**24

    async def after(due: float, waits: Awaitable[object], drops: bool = True) -> None:
        nonlocal at
        start, task = at, asyncio.ensure_future(waits)
        for step in (*(n / 4 for n in range(int(4 * due))), due - 0.05, due):
            assert not task.done()
            at = start + step
            for _ in range(100):
                await asyncio.sleep(0)
        assert isinstance(task.exception(), OSError) == drops

    async def used(new: New) -> None:
        async def opened(late: float, *frames: Frame) -> link.Link:
            relay.late, relay.frames = late, frames
            await (one := new("1.2.0")).open(invite="A", resume=None)
            return one

        monkeypatch.setattr(asyncio.get_running_loop(), "time", lambda: at)
        near, due = link.OPEN_S - 0.5, 2 * link.OPEN_S - 1
        await after(link.OPEN_S, opened(10.5))
        await after(due, opened(near, near, WELCOME), drops=False)
        await after(due, opened(link.OPEN_S - 1, 5.0, LATER, 4.0, LATER))
        quiet = await opened(0.0, WELCOME, raw(PING))
        await after(65, asyncio.wait_for(anext(quiet.messages()), 65))
        stuck = await opened(0.0, WELCOME, pause)
        says, other = (asyncio.ensure_future(stuck.say(flood)) for _ in range(2))
        await after(link.HEARTBEAT_S * 1.5, anext(stuck.messages()))
        assert says.cancel()
        with pytest.raises(asyncio.CancelledError):
            await other
        stuck = await opened(0.0, WELCOME, pause)
        late = asyncio.ensure_future(stuck.say(LATER))
        ends = asyncio.wait_for(stuck.end(flood), 2.5)
        await after(link.CLOSE_S * 2, ends, drops=False)
        assert isinstance(late.exception(), OSError)
        slow = await opened(0.0, WELCOME, pause, 0.75, methodcaller("resume_reading"))
        await after(0.75, slow.end("idle"), drops=False)
        for wire in relay.wires:
            wire.abort()

    use(relay := Scripted(packs=False), used)


def test_a_link_closes_from_outside_and_when_it_is_cancelled() -> None:
    async def stopped(new: New) -> None:
        one, two = new("1.2.0"), new("1.2.0")
        for each, stop in (one, one.close(4400)), (two, two.end("host_ended")):
            both = each.open(invite="A", resume=None), stop
            opened, ended = await asyncio.gather(*both, return_exceptions=True)
            assert isinstance(opened, OSError) and ended is None

    async def used(new: New) -> None:
        one, two = new("1.2.0"), new("1.2.0")
        opens = asyncio.ensure_future(one.open(invite="A", resume=None))
        while not relay.wires:
            await asyncio.sleep(0)
        opens.cancel()
        while not relay.codes:
            await asyncio.sleep(0)
        relay.frames = (WELCOME,)
        await two.open(invite="A", resume=None)
        both = anext(two.messages()), two.close(4400), new("1.2.0").say(LATER)
        read, _, said = await asyncio.gather(*both, return_exceptions=True)
        assert isinstance(read, OSError) and isinstance(said, OSError)
        await two.end("host_left")
        with pytest.raises(OSError):
            await two.say(LATER)

    use(asked := Relay(), stopped)
    assert asked.messages == []
    use(relay := Scripted(), used)
    assert relay.codes == [1000, 4400]
