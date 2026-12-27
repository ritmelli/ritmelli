import asyncio
import json
from collections.abc import Awaitable, Callable, Iterator
from operator import methodcaller
from typing import Any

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
STALLED = WELCOME, methodcaller("pause_reading")


@pytest.fixture(autouse=True)
def untold(capfd: Printed, caplog: Logged, recorded: object) -> Iterator[None]:
    for name, level in ("aiohttp", "WARNING"), ("asyncio", "WARNING"), (None, "NOTSET"):
        caplog.set_level(level, name)
    yield
    assert [*capfd.readouterr(), *caplog.get_records("call"), recorded] == ["", "", []]


class Scripted(RawTestServer):
    def __init__(self, *frames: Frame, status: int = 101, packs: bool = True) -> None:
        super().__init__(self.served)
        self.frames, self.late, self.status, self.packs = frames, 0.0, status, packs
        self.wires, self.codes = list[asyncio.Transport](), list[int | None]()
        self.heard: list[str] = []

    async def served(self, asked: web.BaseRequest) -> web.StreamResponse:
        await asyncio.sleep(self.late)
        if self.status != 101 or asked.path_qs != LINK or not (wire := asked.transport):
            return web.Response(status=self.status, headers={"Location": "/there"})
        await (ws := web.WebSocketResponse(compress=self.packs)).prepare(asked)
        if not callable([*self.frames, None][0]):
            await ws.receive()
        self.wires.append(wire)
        for act in self.frames:
            if callable(act):
                act(wire)
            else:
                await (ws.send_str(act) if isinstance(act, str) else asyncio.sleep(act))
        self.heard += [each.data async for each in ws]
        self.codes.append(ws.close_code)
        return ws


def use(relay: RawTestServer | Relay, used: Callable[[New], Awaitable[None]]) -> None:
    async def connect(asked: ClientRequest, send: ClientHandlerType) -> ClientResponse:
        assert asked.ssl is True
        reply = await send(asked)
        if isinstance(relay, Scripted) and relay.frames == STALLED:
            out = reply.connection and reply.connection.protocol
            assert out is not None and out.transport
            out.transport.set_write_buffer_limits(2**26)
            out.pause_writing()
        return reply

    async def served() -> None:
        async with relay, ClientSession(middlewares=(connect,)) as session:
            await used(lambda app: link.Link(str(relay.make_url("")), app, session))

    asyncio.run(served())


def told(*frames: Frame, last: bytes = b"", **how: Any) -> list[object]:
    heard: list[object] = []

    def leave(wire: asyncio.Transport) -> None:
        wire.write(last)
        wire.close()

    async def used(new: New) -> None:
        one = new("1.2.0")
        try:
            heard.append(await one.open(invite="A", resume=None))
            if last:
                asyncio.get_running_loop().call_soon(leave, relay.wires[0])
                with pytest.raises(OSError):
                    while True:
                        await asyncio.gather(one.say(LATER), one.say(LATER))
            heard.extend([*[each async for each in one.messages()], "end"])
        except Refused as over:
            heard.append(f"{over.reason}{over.__cause__ or over.__context__ or ''}")
        except OSError:
            heard.append("drop")
        if heard[1:]:
            await one.close(1000)

    use(relay := Scripted(*frames or [leave], **how), used)
    return heard + relay.codes


def test_what_the_pc_says_reaches_the_relay_as_the_file_has_it() -> None:
    invited, again, *said, stopped, left = FROM_PC.values()
    later = again | {"app": "1.10.0-beta+2", "resume": ""}
    mixed = [(invited | {"invite": MIXED}, left), (again | {"resume": MIXED}, stopped)]
    whole = LATER.ljust(int(cut.TEXT_MESSAGE_BYTES))

    async def used(new: New) -> None:
        for hello, end in (invited, stopped), (again, left), (later, left), *mixed:
            relay.live, relay.messages = {[*hello.items()][-1]: ""}, []
            one, invite = new(hello["app"]), hello.get("invite", invited["invite"])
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

    use(relay := Relay(), used)
    assert link.HEARTBEAT_S == LIMITS["heartbeat_s"]
    assert cut.TEXT_MESSAGE_BYTES == LIMITS["text_message_bytes"]


def test_each_wait_for_a_silent_relay_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    at, near, big = 0.0, 9.5, "x" * 2**24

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
        await after(link.OPEN_S, opened(10.5))
        await after(2 * link.OPEN_S - 1, opened(near, near, WELCOME), drops=False)
        await after(2 * link.OPEN_S - 1, opened(near - 0.5, 5.0, LATER, 4.0, LATER))
        quiet = await opened(0.0, WELCOME, methodcaller("write", PING))
        await after(65, asyncio.wait_for(anext(quiet.messages()), 65))
        one = await opened(0.0, *STALLED)
        says, other = (asyncio.ensure_future(one.say(big)) for _ in range(2))
        asyncio.get_running_loop().call_later(1, says.cancel)
        await after(link.HEARTBEAT_S * 1.5, anext(one.messages()))
        assert says.cancelled() and other.cancelled()
        one = await opened(0.0, *STALLED)
        late = asyncio.ensure_future(one.say(LATER))
        await after(link.CLOSE_S * 2, asyncio.wait_for(one.end(big), 2.5), drops=False)
        assert isinstance(late.exception(), OSError)
        slow = await opened(0.0, *STALLED, 0.75, methodcaller("resume_reading"))
        await after(0.75, slow.end("idle"), drops=False)
        slow = await opened(0.0, *STALLED, 0.75, methodcaller("resume_reading"))
        both = anext(slow.messages()), slow.end("idle")
        await after(0.75, asyncio.gather(*both, return_exceptions=True), drops=False)
        await after(link.OPEN_S + 0.25, opened(0.0, near, "{", 0.75), drops=False)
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
        opens = asyncio.ensure_future(new("1.2.0").open(invite="A", resume=None))
        relay.frames = 0.0, opens.cancel
        await asyncio.wait({opens})
        relay.frames = (WELCOME,)
        await (one := new("1.2.0")).open(invite="A", resume=None)
        both = anext(one.messages()), one.close(4400), new("1.2.0").say(LATER)
        read, _, said = await asyncio.gather(*both, return_exceptions=True)
        assert isinstance(read, OSError) and isinstance(said, OSError)
        await one.end("host_left")
        with pytest.raises(OSError):
            await one.say(LATER)
        await (last := new("1.2.0")).open(invite="A", resume=None)
        says = asyncio.ensure_future(last.say(big := hex(pow(3, 2**20))))
        await asyncio.sleep(0, await asyncio.sleep(0, await asyncio.sleep(0)))
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(last.end("idle"), 1e-9)
        assert says.done() and relay.heard == [big, '{"type": "end", "reason": "idle"}']

    use(asked := Relay(), stopped)
    assert asked.messages == []
    use(relay := Scripted(), used)
    assert relay.codes == [1000, 4400, 1000]


def test_a_refusal_comes_before_a_say_that_fails_and_gives_its_code() -> None:
    async def used(new: New) -> None:
        await (one := new("1.2.0")).open(invite="A", resume=None)
        reads = asyncio.ensure_future(anext(one.messages()))
        with pytest.raises(OSError):
            while True:
                await one.say(LATER)
        assert isinstance(reads.exception(), Refused)
        await one.end("host_ended")

    use(relay := Scripted(WELCOME, "{", 0.2), used)
    assert relay.codes == [4400]
