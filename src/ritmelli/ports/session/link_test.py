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
from ritmelli.ports.session.cut_test import NOW, filled, message
from ritmelli.ports.session.from_server_test import GIVEN, LATER_END, MIXED
from ritmelli.ports.session.outbound_test import TLS, Outbound
from ritmelli.ports.session.relay_test import FROM_PC, FROM_SERVER, LIMITS, LINK, Relay

type Frame = str | float | Callable[[asyncio.Transport], object]
type New = Callable[[str], link.Link]
type Printed = pytest.CaptureFixture[str]
type Logged = pytest.LogCaptureFixture

UP = link.Welcome(**GIVEN)
ENDED = FROM_SERVER["the call ended"]
END = json.dumps(ENDED)
WELCOME = json.dumps(FROM_SERVER["welcome"])
LATER = json.dumps(relay_test.SHARED["unknown_from_server"][0]["message"])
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
        self.frames, self.status, self.packs = frames, status, packs
        self.wires, self.codes = list[asyncio.Transport](), list[int | None]()
        self.heard, self.late, self.at = list[str](), 0.0, 0.0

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

    async def after(self, due: float, waits: Awaitable[object]) -> object:
        start, task = self.at, asyncio.ensure_future(waits)
        if self.frames == STALLED:
            task.add_done_callback(lambda _: self.wires[-1].abort())
        for step in (*(n / 4 for n in range(int(4 * due))), due - 0.05, due):
            assert not task.done()
            self.at = start + step
            for _ in range(100):
                await asyncio.sleep(0)
        return task.exception() or task.result()


async def use(relay: Scripted | Relay, used: Callable[[New], Awaitable[None]]) -> None:
    async def connect(asked: ClientRequest, send: ClientHandlerType) -> ClientResponse:
        assert asked.ssl is True
        conn = (reply := await send(asked)).connection
        if isinstance(relay, Scripted) and relay.frames == STALLED:
            assert conn and conn.protocol is not None and conn.transport
            conn.transport.set_write_buffer_limits(2**26)
            conn.protocol.pause_writing()
        return reply

    http = isinstance(relay, Scripted) and relay.status != 101
    client = Outbound(TLS).opened() if http else ClientSession(middlewares=(connect,))
    async with relay, client as session:
        await used(lambda app: link.Link(str(relay.make_url("")), app, session))


def told(*frames: Frame, last: bytes = b"", **how: Any) -> list[object]:
    async def used(new: New) -> None:
        one = new("1.2.0")
        try:
            heard.append(await one.open(invite="A", resume=None))
            if last:
                for act in leave:
                    asyncio.get_running_loop().call_soon(act, relay.wires[0])
                with pytest.raises(OSError):
                    while True:
                        await asyncio.gather(one.say(LATER), one.say(LATER))
            heard.extend([*[each async for each in one.messages()], "end"])
        except link.Refused as over:
            heard.append(over.__cause__ or over.__context__ or over.reason)
        except OSError:
            heard.append("drop")
        await one.close(1000)

    heard, leave = list[object](), (methodcaller("write", last), methodcaller("close"))
    asyncio.run(use(relay := Scripted(*frames or leave, **how), used))
    return heard + relay.codes


def test_what_the_pc_says_reaches_the_relay_as_the_file_has_it() -> None:
    async def used(new: New) -> None:
        async def before_hello(message: dict[str, object]) -> None:
            loop.call_soon(loop.create_task, early.end("host_ended"))
            await link.Link.say(early, message)

        early, loop = new("1.2.0"), asyncio.get_running_loop()
        start = (pc := new("1.2.0")).open(invite="A", resume=None)
        got, done = await asyncio.gather(start, pc.close(4400), return_exceptions=True)
        assert isinstance(got, ConnectionError) and done is None
        with patch.object(early, "say", before_hello), pytest.raises(OSError):
            await early.open(invite="A", resume=None)
        assert relay.messages == []
        for attempt in (1, 2):
            await (pc := new("1.2.0")).open(invite=hi["invite"], resume=None)
            if attempt == 2:
                fail = patch.object(Dialed, "send_str", side_effect=OSError)
                with fail, pytest.raises(OSError):
                    await pc.say(relay_test.CAPS)
            await pc.end("host_ended")
            assert relay.messages == [hi] * attempt
        for hello, end in (hi, stop), (again, left), (later, left), *mixed, (hi, None):
            relay.live, relay.messages = {[*hello.items()][-1]: ""}, []
            one, invite = new(hello["app"]), hello.get("invite", hi["invite"])
            up = await one.open(invite=invite, resume=hello.get("resume"))
            for each in messages:
                await one.say(each)
            socket, heard = relay.open[-1][0], one.messages()
            assert await anext(heard) == relay_test.MUTED and up.resume == relay.resume
            if end is None:
                with pytest.raises(ConnectionError):
                    await asyncio.gather(socket.close(), anext(heard))
                assert await one.end("host_ended") is None
                continue
            race = one.say(LATER), one.end(end["reason"]), one.end("host_left")
            io = await asyncio.gather(anext(heard), *race, return_exceptions=True)
            assert io[2:] == [None] * 2 and all(isinstance(e, OSError) for e in io[:2])
            assert (socket.compress, socket.close_code) == (15, 1000)
            assert relay.messages == [hello, *said, *said, json.loads(LATER), end]

    hi, again, *said, stop, left = FROM_PC.values()
    later = again | {"app": "1.10.0-beta+2", "resume": ""}
    mixed = (hi | {"invite": MIXED}, left), (again | {"resume": MIXED}, stop)
    messages = *said, *map(json.dumps, said), LATER.rjust(LIMITS["text_message_bytes"])
    asyncio.run(use(relay := Relay(), used))


def test_each_wait_for_a_silent_relay_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    async def used(new: New) -> None:
        async def opened(late: float, *frames: Frame) -> link.Link:
            relay.late, relay.frames, one = late, frames, new("1.2.0")
            assert await one.open(invite="A", resume=None) == UP
            await one.say(relay_test.CAPS)
            return one

        monkeypatch.setattr(asyncio.get_running_loop(), "time", lambda: relay.at)
        assert type(await after(5, asyncio.wait_for(opened(0), 5))) is TimeoutError
        assert relay.codes == [1000]
        assert isinstance(await after(link.OPEN_S, opened(10.5)), OSError)
        assert isinstance(await after(19, opened(near, near, WELCOME)), link.Link)
        assert isinstance(await after(19, opened(9, 5, LATER, 4, LATER)), OSError)
        mic = (await opened(0, WELCOME, methodcaller("write", PING))).messages()
        assert type(await after(65, asyncio.wait_for(anext(mic), 65))) is TimeoutError
        one, msg = await opened(0, *STALLED), json.dumps(FROM_PC["a reply with data"])
        says, other = (asyncio.ensure_future(one.say(msg + pad)) for _ in range(2))
        asyncio.get_running_loop().call_later(1, says.cancel)
        drop = await after(link.HEARTBEAT_S * 1.5, anext(one.messages()))
        assert isinstance(drop, OSError) and says.cancelled() and other.cancelled()
        for size, due in (262089, 2), (262089, 1.25), (262081, 0.25):
            say = asyncio.create_task((one := await opened(0, *STALLED)).say(msg + pad))
            read = asyncio.ensure_future(anext(one.messages()))
            await asyncio.create_task(one.say(message(NOW, filled(size, NOW, 800))))
            if due < 2:
                asyncio.get_running_loop().call_later(0.25, say.cancel)
            end = asyncio.create_task(one.end("host_ended"))
            out = await after(due, asyncio.wait_for(one.end("host_left"), 2.5))
            assert say.cancelled() and isinstance(read.exception(), ConnectionError)
            with patch.object(Dialed, "send_json", side_effect=AssertionError):
                assert end.result() is out is await one.end("host_left") is None
        for reading in (False, True):
            slow = await opened(0.0, *STALLED, 0.75, methodcaller("resume_reading"))
            read = asyncio.ensure_future(anext(slow.messages())) if reading else None
            assert await after(0.75, slow.end("idle")) is None
            assert read is None or isinstance(read.exception(), OSError)
        error = await after(link.OPEN_S + 0.25, opened(0.0, near, "{", 0.75))
        assert isinstance(error, link.Refused) and error.reason == "refused"
        for delay, due in (0, 4.5), (0.75, 5):
            error = await after(due, asyncio.wait_for(opened(0, 4.5, END, delay), 5))
            assert isinstance(error, link.Refused) and error.reason == "call_ended"

    near, pad, after = 9.5, " " * 2**19, (relay := Scripted(packs=False)).after
    asyncio.run(use(relay, used))


def test_a_stop_drops_pending_reads_and_a_cancel_still_sends_the_end() -> None:
    async def used(new: New) -> None:
        async def late(socket: Dialed) -> object:
            frame = await receive(socket)
            stops.append(asyncio.create_task(stop))
            return await asyncio.sleep(0, frame)

        join = asyncio.create_task((pc := new("1.2.0")).open(invite="A", resume=None))
        relay.frames = methodcaller("write", PING), 0.05, join.cancel
        with patch.object(Dialed, "receive") as pending:
            io = await asyncio.gather(join, pc.end("host_left"), return_exceptions=True)
        assert join.cancelled() and io[1] is None and not pending.called
        receive, stops = Dialed.receive, list[asyncio.Task[None]]()
        relay.frames, stop = (WELCOME,), (opening := new("1.2.0")).close(1000)
        with patch.object(Dialed, "receive", late), pytest.raises(ConnectionError):
            await opening.open(invite="A", resume=None)
        await stops.pop()
        await (one := new("1.2.0")).open(invite="A", resume=None)
        both = anext(one.messages()), one.close(4400), new("1.2.0").say(LATER)
        read, done, said = await asyncio.gather(*both, return_exceptions=True)
        assert done is None and isinstance(read, OSError) and isinstance(said, OSError)
        relay.frames = WELCOME, json.dumps(FROM_SERVER["a command with no arguments"])
        await (last := new("1.2.0")).open(invite="A", resume=None)
        await last.say(caps := json.dumps(relay_test.CAPS))
        stop, end = last.end("host_ended"), '{"type": "end", "reason": "host_ended"}'
        says = asyncio.ensure_future(last.say(big := hex(pow(3, 2**20))))
        await asyncio.sleep(0, await asyncio.sleep(0, await asyncio.sleep(0)))
        with patch.object(Dialed, "receive", late), pytest.raises(ConnectionError):
            await anext(last.messages())
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(stops.pop(), 1e-9)
        assert says.done() and relay.heard == [caps, big, end]
        relay.frames = WELCOME, "{", 0.2
        await (one := new("1.2.0")).open(invite="A", resume=None)
        reads = asyncio.ensure_future(anext(one.messages()))
        with pytest.raises(OSError):
            while True:
                await one.say(LATER)
        assert isinstance(reads.exception(), link.Refused)
        await one.end("host_ended")

    asyncio.run(use(relay := Scripted(), used))
    assert relay.codes == [1000, 1000, 4400, 1000, 4400]


def test_the_pc_reads_the_last_frame_even_after_a_failed_write() -> None:
    assert link.HEARTBEAT_S == LIMITS["heartbeat_s"]
    assert cut.TEXT_MESSAGE_BYTES == LIMITS["text_message_bytes"]
    bad = [(e["text"], 4400) for e in relay_test.SHARED["refused_from_server"][:2]]
    wrong = {b'\x82\x0d{"type": "a"}': 4400, b"\x81\x01\xff": 1007, b"\xf1\x00": 1002}
    for frame, code in *wrong.items(), (b"\x81\x7e" + (8193).to_bytes(2), 1009):
        assert told(WELCOME, methodcaller("write", frame)) == [UP, "refused", code]
    due = [UP, json.loads(LATER), ENDED, "end", 1000]
    for packs in (True, False):
        assert told(WELCOME, LATER.ljust(8192), END, packs=packs) == due
        for text, code in [*bad, (LATER.ljust(8193), 1009), (LATER.ljust(9216), 1009)]:
            assert told(text, WELCOME, packs=packs) == ["refused", code]
            assert told(WELCOME, text, END, packs=packs) == [UP, "refused", code]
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
        got, s = [UP, end | {"reason": due}, "end"], json.dumps(end)
        assert (told(s, WELCOME), told(WELCOME, s, END)) == ([due, 1000], [*got, 1000])
        framed = b"\x81\x7e" + len(s).to_bytes(2) + s.encode()
        for last in (framed, PING * 2 + framed):
            with patch("aiohttp.ClientWebSocketResponse.send_str", side_effect=OSError):
                assert told(last=last)[:1] == [due]
            assert told(WELCOME, last=last)[:3] == got
    said = [m for m in FROM_SERVER.values() if m["type"] in ("mic", "command")]
    said.append(json.loads(LATER))
    *msgs, new = map(json.dumps, [*said, FROM_SERVER["welcome"] | {"resume": "C" * 43}])
    assert told(*msgs, WELCOME, new, *msgs, END) == [UP, *said, ENDED, "end", 1000]
