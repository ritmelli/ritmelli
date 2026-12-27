import asyncio
import json
from collections.abc import Awaitable, Callable, Iterator
from operator import methodcaller
from typing import Any
from unittest.mock import patch

import pytest
from aiohttp import ClientHandlerType, ClientRequest, ClientResponse, ClientSession, web
from aiohttp import ClientWebSocketResponse as Dialed
from aiohttp.test_utils import RawTestServer

from ritmelli.ports.session import cut, link, relay_test
from ritmelli.ports.session.from_server import Refused, Welcome
from ritmelli.ports.session.from_server_test import GIVEN, LATER_END, MIXED
from ritmelli.ports.session.relay_test import FROM_PC, FROM_SERVER, LIMITS, LINK, Relay

type Frame = str | float | Callable[[asyncio.Transport], object]
type New = Callable[[str], link.Link]
type Printed = pytest.CaptureFixture[str]
type Logged = pytest.LogCaptureFixture

UP = Welcome(**GIVEN)
ENDED = FROM_SERVER["the call ended"]
END = json.dumps(ENDED)
WELCOME = json.dumps(FROM_SERVER["welcome"])
LATER_MESSAGE = relay_test.SHARED["unknown_from_server"][0]["message"]
LATER = json.dumps(LATER_MESSAGE)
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


async def use(relay: Scripted | Relay, used: Callable[[New], Awaitable[None]]) -> None:
    async def connect(asked: ClientRequest, send: ClientHandlerType) -> ClientResponse:
        assert asked.ssl is True
        conn = (reply := await send(asked)).connection
        if isinstance(relay, Scripted) and relay.frames == STALLED:
            assert conn and conn.protocol is not None and conn.transport
            conn.transport.set_write_buffer_limits(2**26)
            conn.protocol.pause_writing()
        return reply

    async with relay, ClientSession(middlewares=(connect,)) as session:
        await used(lambda app: link.Link(str(relay.make_url("")), app, session))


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

    asyncio.run(use(relay := Scripted(*frames or [leave], **how), used))
    return heard + relay.codes


def test_what_the_pc_says_reaches_the_relay_as_the_file_has_it() -> None:
    invited, again, *said, stopped, left = FROM_PC.values()
    later = again | {"app": "1.10.0-beta+2", "resume": ""}
    mixed = [(invited | {"invite": MIXED}, left), (again | {"resume": MIXED}, stopped)]
    whole = LATER.ljust(int(cut.TEXT_MESSAGE_BYTES))

    async def used(new: New) -> None:
        one, two, early = (new("1.2.0") for _ in range(3))
        for each, stop in (one, one.close(4400)), (two, two.end("host_ended")):
            both = each.open(invite="A", resume=None), stop
            opened, ended = await asyncio.gather(*both, return_exceptions=True)
            assert isinstance(opened, OSError) and ended is None

        async def before_hello(message: object) -> None:
            await early.end("host_ended")

        with patch.object(early, "say", before_hello), pytest.raises(OSError):
            await early.open(invite="A", resume=None)
        assert relay.messages == []
        await (welcomed := new("1.2.0")).open(invite=invited["invite"], resume=None)
        await welcomed.end("host_ended")
        assert relay.messages == [invited]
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
            assert ended[2] is None and all(isinstance(e, OSError) for e in ended[:2])
            assert (socket.compress, socket.close_code) == (15, 1000)
            assert relay.messages == [hello, *said, *said, LATER_MESSAGE, end]

    asyncio.run(use(relay := Relay(), used))
    assert link.HEARTBEAT_S == LIMITS["heartbeat_s"]
    assert cut.TEXT_MESSAGE_BYTES == LIMITS["text_message_bytes"]


def test_each_wait_for_a_silent_relay_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    at, near, big = 0.0, 9.5, "x" * 2**24

    async def after(due: float, waits: Awaitable[object]) -> object:
        nonlocal at
        start, task = at, asyncio.ensure_future(waits)
        for step in (*(n / 4 for n in range(int(4 * due))), due - 0.05, due):
            assert not task.done()
            at = start + step
            for _ in range(100):
                await asyncio.sleep(0)
        return task.exception() or task.result()

    async def used(new: New) -> None:
        async def opened(late: float, *frames: Frame) -> link.Link:
            relay.late, relay.frames, one = late, frames, new("1.2.0")
            assert await one.open(invite="A", resume=None) == UP
            await one.say(relay_test.CAPS)
            return one

        monkeypatch.setattr(asyncio.get_running_loop(), "time", lambda: at)
        assert isinstance(await after(link.OPEN_S, opened(10.5)), OSError)
        assert isinstance(await after(19, opened(near, near, WELCOME)), link.Link)
        chatty = opened(near - 0.5, 5.0, LATER, 4.0, LATER)
        assert isinstance(await after(2 * link.OPEN_S - 1, chatty), OSError)
        quiet = await opened(0.0, WELCOME, methodcaller("write", PING))
        wait = asyncio.wait_for(anext(quiet.messages()), 65)
        assert isinstance(await after(65, wait), TimeoutError)
        one = await opened(0.0, *STALLED)
        says, other = (asyncio.ensure_future(one.say(big)) for _ in range(2))
        asyncio.get_running_loop().call_later(1, says.cancel)
        drop = await after(link.HEARTBEAT_S * 1.5, anext(one.messages()))
        assert isinstance(drop, OSError) and says.cancelled() and other.cancelled()
        late = asyncio.ensure_future((one := await opened(0.0, *STALLED)).say(LATER))
        ending = asyncio.wait_for(one.end(big), 2.5)
        ended = await after(link.CLOSE_S * 2, ending)
        for wire in relay.wires:
            wire.abort()
        assert ended is None and isinstance(late.exception(), OSError)
        for reading in (False, True):
            slow = await opened(0.0, *STALLED, 0.75, methodcaller("resume_reading"))
            read = asyncio.ensure_future(anext(slow.messages())) if reading else None
            assert await after(0.75, slow.end("idle")) is None
            assert read is None or isinstance(read.exception(), OSError)
        error = await after(link.OPEN_S + 0.25, opened(0.0, near, "{", 0.75))
        assert isinstance(error, Refused) and error.reason == "refused"

    asyncio.run(use(relay := Scripted(packs=False), used))


def test_a_stop_drops_pending_reads_and_a_cancel_still_sends_the_end() -> None:
    async def used(new: New) -> None:
        opens = asyncio.create_task(new("1.2.0").open(invite="A", resume=None))
        relay.frames = 0.0, opens.cancel
        await asyncio.wait({opens})
        receive, stops = Dialed.receive, list[asyncio.Task[None]]()

        async def late(socket: Dialed) -> object:
            frame = await receive(socket)
            stops.append(asyncio.create_task(stop))
            return await asyncio.sleep(0, frame)

        relay.frames, stop = (WELCOME,), (opening := new("1.2.0")).close(1000)
        with patch.object(Dialed, "receive", late), pytest.raises(ConnectionError):
            await opening.open(invite="A", resume=None)
        await stops.pop()
        await (one := new("1.2.0")).open(invite="A", resume=None)
        both = anext(one.messages()), one.close(4400), new("1.2.0").say(LATER)
        read, done, said = await asyncio.gather(*both, return_exceptions=True)
        assert done is None and isinstance(read, OSError) and isinstance(said, OSError)
        await one.end("host_left")
        with pytest.raises(OSError):
            await one.say(LATER)
        relay.frames = WELCOME, json.dumps(FROM_SERVER["a command with no arguments"])
        await (last := new("1.2.0")).open(invite="A", resume=None)
        await last.say(caps := json.dumps(relay_test.CAPS))
        stop = last.end("host_ended")
        says = asyncio.ensure_future(last.say(big := hex(pow(3, 2**20))))
        await asyncio.sleep(0, await asyncio.sleep(0, await asyncio.sleep(0)))
        with patch.object(Dialed, "receive", late), pytest.raises(ConnectionError):
            await anext(last.messages())
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(stops.pop(), 1e-9)
        assert says.done()
        assert relay.heard == [caps, big, '{"type": "end", "reason": "host_ended"}']

    asyncio.run(use(relay := Scripted(), used))
    assert relay.codes == [1000, 1000, 4400, 1000]


def test_a_broken_message_gives_its_code_before_a_say_fails() -> None:
    async def used(new: New) -> None:
        await (one := new("1.2.0")).open(invite="A", resume=None)
        reads = asyncio.ensure_future(anext(one.messages()))
        with pytest.raises(OSError):
            while True:
                await one.say(LATER)
        assert isinstance(reads.exception(), Refused)
        await one.end("host_ended")

    asyncio.run(use(relay := Scripted(WELCOME, "{", 0.2), used))
    assert relay.codes == [4400]
    for text in (e["text"] for e in relay_test.SHARED["refused_from_server"][:2]):
        assert told(text, WELCOME) == ["refused", 4400]
        assert told(WELCOME, text, END) == [UP, "refused", 4400]
    wrong = {b'\x82\x0d{"type": "a"}': 4400, b"\x81\x01\xff": 1007, b"\xf1\x00": 1002}
    wrong[b"\x81\x7e" + (8193).to_bytes(2)] = 1009
    for frame, code in wrong.items():
        assert told(WELCOME, methodcaller("write", frame)) == [UP, "refused", code]
    due = [UP, LATER_MESSAGE, ENDED, "end", 1000]
    for packs in (True, False):
        assert told(WELCOME, LATER.ljust(8192), END, packs=packs) == due
        for long in (LATER.ljust(8193), LATER.ljust(9 * 1024)):
            assert told(long, WELCOME, packs=packs) == ["refused", 1009]
            assert told(WELCOME, long, END, packs=packs) == [UP, "refused", 1009]


def test_the_pc_reads_to_the_end_even_after_a_failed_write() -> None:
    closes = {1000: "drop", 1001: "drop", 4401: "expired", 4426: "outdated"}
    closes |= dict.fromkeys((1002, 1007, 1009, 4400), "refused")
    frames = [(b"\x88\x02" + n.to_bytes(2), due) for n, due in closes.items()]
    for frame, due in [*frames, (b"\x88\x00", "drop"), (PING, "drop")]:
        act = methodcaller("abort") if frame == PING else methodcaller("write", frame)
        assert [*told(0.0, act)[:1], *told(WELCOME, act)[:2]] == [due, UP, due]
        for end in (frame, PING * 2 + frame):
            assert [*told(last=end)[:1], *told(WELCOME, last=end)[:2]] == [due, UP, due]
    assert told(status=302) == told(status=503) == ["drop"]
    for end, due in (ENDED, ENDED["reason"]), (LATER_END["message"], LATER_END["then"]):
        heard, text = [UP, end | {"reason": due}, "end"], json.dumps(end)
        assert told(text, WELCOME) == [due, 1000]
        assert told(WELCOME, text, END) == [*heard, 1000]
        framed = b"\x81\x7e" + len(text).to_bytes(2) + text.encode()
        for last in (framed, PING * 2 + framed):
            with patch("aiohttp.ClientWebSocketResponse.send_str", side_effect=OSError):
                assert told(last=last)[:1] == [due]
            assert told(WELCOME, last=last)[:3] == heard
    said = [m for m in FROM_SERVER.values() if m["type"] in ("mic", "command")]
    said.append(LATER_MESSAGE)
    texts = [*map(json.dumps, said)]
    second = json.dumps(FROM_SERVER["welcome"] | {"resume": "C" * 43})
    assert told(*texts, WELCOME, second, *texts, END) == [UP, *said, ENDED, "end", 1000]
