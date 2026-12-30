import asyncio
import ssl
from collections.abc import Awaitable, Callable
from contextlib import AbstractContextManager
from itertools import product
from typing import Any, get_args, override
from unittest.mock import AsyncMock, patch

import pytest
from aiohttp import ClientError, ClientWebSocketResponse, WSMsgType, web
from aiohttp.http import WebSocketWriter as Writer
from aiohttp.test_utils import TestClient

from ritmelli.ports.session import audio_link, relay_test
from ritmelli.ports.session.audio_link import TURNS_PER_PING, After, AudioLink
from ritmelli.ports.session.outbound import Outbound
from ritmelli.ports.session.outbound_test import TLS
from ritmelli.ports.session.relay_test import LIMITS, Held, Relay, block, framed, stamp

SOUND, TIME, PART = framed("audio_from_pc")
REFUSAL = b"\x88\2" + (4400).to_bytes(2)
HEARD = b"\x8a\5heard"
write = Writer.send_frame


class Voice:
    def __init__(self, *messages: bytes | Exception) -> None:
        self.left, self.steps = list(messages), list[object]()

    def start(self, link: AudioLink, resume: str) -> asyncio.Task[After]:
        run = link.run(resume, self, lambda: self.steps.append("opened"))
        return asyncio.create_task(run)

    def part(self) -> bytes:
        self.steps.append("part")
        return PART

    def due(self) -> bytes:
        self.steps.append("turn")
        if isinstance(message := self.left.pop(0) if self.left else b"", Exception):
            raise message
        return message


class Slow(Relay):
    def __init__(self) -> None:
        super().__init__()
        self.reads = asyncio.Event()
        self.taken, self.ended = asyncio.Queue[Held](), asyncio.Queue[Any]()

    @override
    async def served(self, request: web.Request) -> web.StreamResponse:
        if self.audio_answer in (403, 404, 500, 502, 503):
            await self.reads.wait()
            return web.Response(status=self.audio_answer)
        self.ended.put_nowait(answer := await super().served(request))
        return answer

    @override
    async def listen(self, held: Held) -> None:
        self.taken.put_nowait(held)
        held[1].pause_reading()
        await self.reads.wait()
        held[1].resume_reading()
        await super().listen(held)


def played(said: Callable[[AudioLink, Slow], Awaitable[None]], within: int) -> None:
    async def served() -> None:
        async with TestClient(relay := Slow()) as pc, Outbound(TLS).opened() as session:
            await relay_test.linked(relay, pc)
            try:
                await said(AudioLink(str(relay.make_url("/").origin()), session), relay)
            finally:
                relay.reads.set()

    asyncio.run(asyncio.wait_for(served(), within))


def running_tasks() -> list[asyncio.Task[Any]]:
    return [each for each in asyncio.all_tasks() if "audio_link.py" in repr(each)]


async def heard(ws: Writer, data: bytes, opcode: int, compress: int = 0) -> None:
    if ws.use_mask and data == b"heard":
        ws.protocol.data_received(HEARD)
    else:
        await write(ws, data, opcode, compress)


async def later(seconds: float) -> None:
    clock = (loop := asyncio.get_running_loop()).time
    loop.time = lambda: clock() + seconds
    for _ in range(20):
        await asyncio.sleep(0)


def frozen() -> AbstractContextManager[object]:
    now = (loop := asyncio.get_running_loop()).time()
    return patch.object(loop, "time", lambda: now)


@pytest.fixture(autouse=True)
def waited(monkeypatch: pytest.MonkeyPatch) -> list[object]:
    dt: list[object] = []
    monkeypatch.setattr(audio_link, "sleep", lambda s=0: asyncio.sleep(0, dt.append(s)))
    return dt


def test_each_message_leaves_whole_on_its_turn(waited: list[object]) -> None:
    async def said(link: AudioLink, relay: Slow) -> None:
        async def seen(ws: Writer, data: bytes, opcode: int, compress: int = 0) -> None:
            await send(ws, data, opcode, compress)
            if data == whole:
                await later(3600)
            if ws.use_mask and (data or opcode != WSMsgType.PING):
                voice.steps.append(data or opcode)

        send, wait = Writer.send_frame, audio_link.SEND_EVERY_S
        relay.reads.set()
        whole = b"".join(block(2400 * i, 2400) for i in range(13)) + block(31_200, 1442)
        assert len(whole) == LIMITS["audio_message_bytes"]
        sent = [b"", stamp(0), whole, PART + block(32_642, 240)] + [stamp(32_882)] * 100
        with patch.object(Writer, "send_frame", seen):
            running = (voice := Voice(*sent)).start(link, relay.resume)
            voice.steps = waited
            while voice.left:
                await asyncio.sleep(0)
            running.cancel()
            await asyncio.wait((running,))
        steps = list[object]()
        for turn, data in enumerate(sent):
            steps += [b"heard"] * (turn % TURNS_PER_PING == 0) + [wait, "turn"]
            steps += [data] * bool(data)
        assert voice.steps == ["opened", *steps, wait, "part", PART, (1000).to_bytes(2)]
        assert running.cancelled() and b"".join(relay.frames) == b"".join(sent) + PART
        asked = relay.requests[-1]
        shown = [name for name, each in asked.headers.items() if relay.resume in each]
        assert (asked.query_string, shown) == ("", ["Authorization"])
        assert "Sec-WebSocket-Extensions" not in asked.headers

    played(said, 3605)
    assert 0 < audio_link.SEND_EVERY_S < LIMITS["audio_time_every_ms"] / 1000
    assert audio_link.HEARTBEAT_S == LIMITS["heartbeat_s"]


def test_each_answer_of_the_relay_says_when_to_open_again_and_none_shows_the_resume(
    caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    async def said(link: AudioLink, relay: Slow) -> None:
        async def told(by: AudioLink = link) -> tuple[After, list[object]]:
            given.add(after := await (voice := Voice()).start(by, relay.resume))
            return after, voice.steps

        relay.reads.set()
        given, http = set[After](), (401, 403, 404, 429, 500, 502, 503)
        for code in (*http, 1000, 1001, 1011, 1012, 1013, 4400, 4401):
            relay.audio_answer = code
            after = {401: "next_link", 4400: "never"}.get(code, "again")
            assert await told() == (after, [] if code in http else ["opened", "part"])
        relay.redirect = "http://127.0.0.1:1/elsewhere"
        assert await told() == ("again", [])
        unsigned = AsyncMock(side_effect=ssl.SSLCertVerificationError)
        asyncio.get_running_loop().create_connection = unsigned
        there = str(relay.make_url("/").origin().with_scheme("https"))
        async with Outbound(TLS).opened() as session:
            assert await told(AudioLink(there, session)) == ("again", [])
        [tried] = unsigned.await_args_list
        tried.kwargs["sock"].close()
        assert tried.kwargs["ssl"] is TLS and given == set(get_args(After))
        assert relay.resume not in "".join([caplog.text, *capfd.readouterr()])

    caplog.set_level("DEBUG")
    played(said, 8)


@patch.object(ClientWebSocketResponse, "pong", AsyncMock(side_effect=ClientError))
def test_the_voice_stops_and_the_end_is_whole(caplog: pytest.LogCaptureFixture) -> None:
    async def said(link: AudioLink, relay: Slow) -> None:
        relay.reads.set()
        wrongs = (), (ZeroDivisionError(),), (OSError(22, "lost"),)
        stops = [(n, err) for err in wrongs for n in range(int(not err), 9)]
        for given, every, (cancels, wrong) in product(range(3), (0, 1), stops):
            left, sent = cancels, [SOUND, TIME][:given]
            running = (voice := Voice(*sent, *wrong, SOUND)).start(link, relay.resume)
            socket, transport = await relay.taken.get()
            while not running.done():
                transport.write(b"" if every else b"\x8a\0")
                if left and "opened" in voice.steps and len(voice.left) == 1:
                    left -= 1
                    for each in running_tasks() if every else [running]:
                        each.cancel()
                await asyncio.sleep(0)
            assert running.cancelled() if cancels else running.exception() in wrong
            assert not running_tasks() and (every or socket.close_code == 1000)
            assert (await relay.ended.get()).close_code == 1000
            assert (relay.frames, len(voice.left)) == ([*sent, PART], 1)
            relay.frames.clear()
        for last, turns in product((REFUSAL, b"\x89\0"), range(40)):
            running = Voice().start(link, relay.resume)
            (await relay.taken.get())[1].write(last)
            for _ in range(turns):
                await asyncio.sleep(0)
            asked = running.cancel()
            await asyncio.wait((running,))
            assert running.cancelled() if asked else running.result() in get_args(After)

    played(said, 5)
    assert "audio_link" not in caplog.text


def test_refusal_during_a_write_and_other_drops() -> None:
    async def said(link: AudioLink, relay: Slow) -> None:
        async def held(ws: Writer, data: bytes, opcode: int, compress: int = 0) -> None:
            await send(ws, data, opcode, compress)
            if data == PART and pending_ping:
                ws.protocol.data_received(ping)
            control = opcode in (WSMsgType.PONG, WSMsgType.CLOSE)
            if ws.use_mask and control and (ready or isinstance(sound, bytes)):
                if opcode == WSMsgType.PONG:
                    assert data == b"ping"
                    wire.write(REFUSAL)
                if not ready:
                    raise ClientError
                voice.left[:] = [ready]
                await asyncio.sleep(0.02)
                await later(1.1)
                await asyncio.Event().wait()

        send, ping, at = heard, b"\x89\4ping", stamp(0)
        for sound, last, after, ready, pending_ping in (
            *((TimeoutError(), REFUSAL, "never", None, p) for p in (True, False)),
            (TimeoutError(), b"\x8a\0" + REFUSAL, "never", SOUND, False),
            (at, REFUSAL, "never", TimeoutError(), False),
            *((at, m, "never", SOUND, False) for m in (REFUSAL, ping, ping + REFUSAL)),
            (at, REFUSAL, "never", None, False),
            (at, b"\x82\x7e\4\1" + bytes(1025), "again", None, False),
            (at, b"", "again", None, False),
            (bytes(9_000_000), REFUSAL, "never", None, False),
        ):
            with patch.object(Writer, "send_frame", held):
                running = (voice := Voice(*[sound] * 9000)).start(link, relay.resume)
                socket, wire = await relay.taken.get()
                if isinstance(sound, TimeoutError):
                    wire.resume_reading()
                    assert await socket.receive_bytes() == PART
                else:
                    await socket.send_str("later")
                    await socket.send_bytes(bytes(1024))
                    await asyncio.sleep(0.02)
                wire.write(last) if last else wire.abort()
                assert await running == after and voice.left, f"{pending_ping=}"
            if ready and isinstance(sound, bytes):
                assert voice.left == [ready]
                wire.resume_reading()
                assert PART not in [frame.data async for frame in socket]

    played(said, 8)


@pytest.mark.parametrize("blocked", [True, False])
def test_a_silent_relay_cannot_extend_opening_or_shutdown(blocked: bool) -> None:
    async def delayed(ws: Writer, data: bytes, opcode: int, compress: int = 0) -> None:
        await send(ws, data, opcode, compress)
        if ws.use_mask and (data == PART or opcode == WSMsgType.CLOSE):
            writes.append(data)
            await release.wait()
            if data == PART:
                ws.protocol.data_received(b"\x89\x04ping")
                raise BrokenPipeError

    @patch.object(Writer, "send_frame", delayed)
    async def said(link: AudioLink, relay: Slow) -> None:
        bad, drop, stop = voices = Voice(), Voice(), Voice(TIME)
        failing, lost, ending = [v.start(link, relay.resume) for v in voices]
        while not (bad.steps and drop.steps) or stop.left:
            await asyncio.sleep(0)
        bad.left[:], drop.left[:] = [wrong := ValueError()], [ConnectionError()]
        relay.audio_answer = 503
        opening = Voice().start(link, relay.resume)
        with frozen():
            asyncio.get_running_loop().call_later(2 if blocked else 0.5, release.set)
            for seconds, over in ((0.5, 0), (0.1, 0), (0.6, 3), (8.2, 3), (0.7, 4)):
                ending.cancel()
                while len(writes) < (3 if blocked or not release.is_set() else 6):
                    await asyncio.sleep(0)
                await later(seconds)
                done = [t for t in (failing, lost, ending, opening) if t.done()]
                assert len(done) == over
        assert failing.exception() is wrong and ending.cancelled()
        assert lost.result() == opening.result() == "again" and not running_tasks()
        for _, wire in [await relay.taken.get() for _ in voices]:
            wire.resume_reading()
            while not wire.is_closing():
                await asyncio.sleep(0)

    writes, release, send = list[bytes](), asyncio.Event(), heard
    played(said, 15)
