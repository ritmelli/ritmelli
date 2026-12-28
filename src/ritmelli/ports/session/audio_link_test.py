import asyncio
import ssl
from collections.abc import Awaitable, Callable
from itertools import product
from typing import Any, get_args, override
from unittest.mock import AsyncMock, patch

import pytest
from aiohttp import ClientError, WSMessage, WSMsgType, web
from aiohttp import ClientWebSocketResponse as WS
from aiohttp.http import WebSocketWriter as Writer
from aiohttp.test_utils import TestClient

from ritmelli.ports.session import audio_link, relay_test
from ritmelli.ports.session.audio_link import After, AudioLink
from ritmelli.ports.session.outbound import Outbound
from ritmelli.ports.session.outbound_test import TLS
from ritmelli.ports.session.relay_test import LIMITS, Held, Relay, block, framed, stamp

SOUND, TIME, PART = framed("audio_from_pc")
REFUSAL = b"\x88\2" + (4400).to_bytes(2)


class Voice:
    def __init__(self, *messages: bytes | Exception) -> None:
        self.left = [*messages]
        self.steps: list[object] = []

    def part(self) -> bytes:
        self.steps.append("part")
        return PART

    def due(self) -> bytes:
        if not self.left:
            return b""
        asyncio.get_running_loop().call_soon(self.steps.append, "turn")
        if isinstance(message := self.left.pop(0), Exception):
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


def started(link: AudioLink, voice: Voice, resume: str) -> asyncio.Task[After]:
    run = link.run(resume, voice, lambda: voice.steps.append("opened"))
    return asyncio.create_task(run)


def running_tasks() -> list[asyncio.Task[Any]]:
    return [each for each in asyncio.all_tasks() if "audio_link.py" in repr(each)]


async def later(seconds: float) -> None:
    """Lets what is under way settle, then moves the clock of the loop ahead."""
    await asyncio.sleep(0.02)
    clock = (loop := asyncio.get_running_loop()).time
    loop.time = lambda: clock() + seconds
    for _ in range(50):
        await asyncio.sleep(0)


@pytest.fixture(autouse=True)
def waited(monkeypatch: pytest.MonkeyPatch) -> list[object]:
    async def passed(seconds: float) -> None:
        await asyncio.sleep(0)
        seen.append(seconds)

    seen: list[object] = []
    monkeypatch.setattr(audio_link, "sleep", passed)
    return seen


def test_each_message_leaves_whole_on_its_turn(waited: list[object]) -> None:
    async def said(link: AudioLink, relay: Slow) -> None:
        async def seen(ws: Writer, data: bytes, opcode: int, compress: int = 0) -> None:
            if ws.use_mask:
                voice.steps.append(data or opcode)
            await send(ws, data, opcode, compress)
            if data == whole:
                await later(3600)

        send = Writer.send_frame
        relay.reads.set()
        loud = [block(2400 * i, 2400) for i in range(13)] + [block(31_200, 1442)]
        whole, still = b"".join(loud), [stamp(32_882)] * 100
        assert len(whole) == LIMITS["audio_message_bytes"]
        sent = [b"", stamp(0), whole, PART + block(32_642, 240), *still]
        with patch.object(Writer, "send_frame", seen):
            running = started(link, voice := Voice(*sent), relay.resume)
            voice.steps = waited
            while voice.left:
                await asyncio.sleep(0)
            running.cancel()
            await asyncio.wait((running,))
        turns = ([audio_link.SEND_EVERY_S, each, "turn"] for each in sent)
        steps = [step for turn in turns for step in turn if step != b""]
        assert voice.steps == ["opened", *steps, "part", PART, (1000).to_bytes(2)]
        assert running.cancelled() and b"".join(relay.frames) == b"".join(sent) + PART
        asked = relay.requests[-1]
        shown = [name for name, each in asked.headers.items() if relay.resume in each]
        assert (asked.query_string, shown) == ("", ["Authorization"])
        assert "Sec-WebSocket-Extensions" not in asked.headers

    played(said, 3605)
    assert 0 < audio_link.SEND_EVERY_S < LIMITS["audio_time_every_ms"] / 1000


def test_each_answer_of_the_relay_says_when_to_open_again_and_none_shows_the_resume(
    caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    async def said(link: AudioLink, relay: Slow) -> None:
        async def told(by: AudioLink = link) -> tuple[After, list[object]]:
            given.add(after := await started(by, voice := Voice(), relay.resume))
            return after, voice.steps

        async def hang_up(r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
            greetings.append(await r.read(65536))
            w.close()

        for blocked in (False, True):
            await refused_after_part(link, relay, blocked)
        relay.reads.set()
        for relay.audio_answer in (401, 403, 404, 429, 500, 502, 503):
            after = "next_link" if relay.audio_answer == 401 else "again"
            assert await told() == (after, [])
        for relay.audio_answer in (1000, 1001, 1011, 1012, 1013, 4400, 4401):
            after = "never" if relay.audio_answer == 4400 else "again"
            assert await told() == (after, ["opened", "part"])
        relay.redirect = "http://127.0.0.1:1/elsewhere"
        assert await told() == ("again", [])
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        tls.set_alpn_protocols(["the-given-tls"])
        other = await asyncio.start_server(hang_up, "127.0.0.1", 0)
        there = f"https://127.0.0.1:{other.sockets[0].getsockname()[1]}"
        async with other, Outbound(tls).opened() as session:
            assert await told(AudioLink(there, session)) == ("again", [])
            assert [b"the-given-tls" in each for each in greetings] == [True]
            unsigned = AsyncMock(side_effect=ssl.SSLCertVerificationError)
            asyncio.get_running_loop().create_connection = unsigned
            assert await told(AudioLink(there, session)) == ("again", [])
            [tried] = unsigned.await_args_list
            tried.kwargs["sock"].close()
            assert tried.kwargs["ssl"] is tls
        assert given == set(get_args(After))
        assert relay.resume not in "".join([caplog.text, *capfd.readouterr()])

    given, greetings = set[After](), list[bytes]()
    caplog.set_level("DEBUG")
    played(said, 8)


@patch.object(WS, "pong", AsyncMock(side_effect=ClientError))
def test_the_voice_stops_and_the_end_is_whole(caplog: pytest.LogCaptureFixture) -> None:
    async def said(link: AudioLink, relay: Slow) -> None:
        relay.reads.set()
        first, unread = [SOUND, TIME], block(240, 240)
        wrongs = (), (ZeroDivisionError(),), (OSError(22, "lost"),)
        stops = [(n, err) for err in wrongs for n in range(int(not err), 9)]
        for given, every, (cancels, wrong) in product(range(3), (0, 1), stops):
            left, sent = cancels, first[:given]
            running = started(link, voice := Voice(*sent, *wrong, unread), relay.resume)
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
            running = started(link, Voice(), relay.resume)
            (await relay.taken.get())[1].write(last)
            for _ in range(turns):
                await asyncio.sleep(0)
            asked = running.cancel()
            await asyncio.wait((running,))
            assert running.cancelled() == asked

    played(said, 5)
    assert "audio_link" not in caplog.text


def test_refusal_during_a_write_and_other_drops() -> None:
    async def said(link: AudioLink, relay: Slow) -> None:
        async def marked(ws: WS) -> WSMessage:
            if (msg := await receive(ws)).data == 4400:
                voice.left[:] = [ready or OSError(22, "lost")]
                received.set()
            return msg

        async def held(ws: Writer, data: bytes, opcode: int, compress: int = 0) -> None:
            await send(ws, data, opcode, compress)
            if ws.use_mask and opcode in (WSMsgType.PONG, WSMsgType.CLOSE):
                if opcode == WSMsgType.PONG:
                    assert data == b"ping"
                    wire.write(REFUSAL)
                    await (asyncio.Event() if ready else received).wait()
                if ready:
                    await later(1.1)
                    await asyncio.Event().wait()
                raise ClientError

        send, receive = Writer.send_frame, WS.receive
        ping = b"\x89\4ping"
        for sound, last, after, ready in (
            (stamp(0), REFUSAL, "never", TimeoutError()),
            (stamp(0), REFUSAL, "never", SOUND),
            (stamp(0), ping, "never", SOUND),
            (stamp(0), ping, "never", None),
            (stamp(0), ping + REFUSAL, "never", SOUND),
            (stamp(0), REFUSAL, "never", None),
            (stamp(0), b"\x82\x7e\4\1" + bytes(1025), "again", None),
            (stamp(0), b"", "again", None),
            (bytes(9_000_000), REFUSAL, "never", None),
        ):
            received = asyncio.Event()
            running = started(link, voice := Voice(*[sound] * 9000), relay.resume)
            socket, wire = await relay.taken.get()
            with (
                patch.object(WS, "receive", marked),
                patch.object(Writer, "send_frame", held),
            ):
                await socket.send_str("later")
                await socket.send_bytes(bytes(1024))
                await asyncio.sleep(0.02)
                wire.write(last) if last else wire.abort()
                assert await running == after and voice.left
            if ready:
                assert voice.left == [ready]
                wire.resume_reading()
                assert PART not in [frame.data async for frame in socket]

    played(said, 8)


async def refused_after_part(link: AudioLink, relay: Slow, blocked: bool) -> None:
    async def goodbye(ws: Writer, code: int, message: bytes) -> None:
        await close(ws, code, message)
        if blocked and ws.use_mask:
            writing.set()
            await asyncio.Event().wait()

    writing, close = asyncio.Event(), Writer.close
    with patch.object(Writer, "close", goodbye):
        refused = started(link, Voice(TimeoutError()), relay.resume)
        socket, wire = await relay.taken.get()
        wire.resume_reading()
        assert await socket.receive_bytes() == PART
        if blocked:
            await writing.wait()
        wire.write(b"\x8a\0" + REFUSAL)
        await later(1.1)
        assert refused.result() == "never" and not running_tasks()


@pytest.mark.parametrize("blocked", [True, False])
def test_a_silent_relay_cannot_extend_opening_or_shutdown(blocked: bool) -> None:
    async def delayed(ws: Writer, data: bytes, opcode: int, compress: int = 0) -> None:
        await send(ws, data, opcode, compress)
        if ws.use_mask and (data == PART or opcode == WSMsgType.CLOSE):
            await release.wait()
            if data == PART:
                raise BrokenPipeError

    async def said(link: AudioLink, relay: Slow) -> None:
        bad = Voice(wrong := ZeroDivisionError())
        failing = started(link, bad, relay.resume)
        lost = started(link, out := Voice(ConnectionError()), relay.resume)
        ending = started(link, voice := Voice(stamp(0)), relay.resume)
        while voice.left or bad.left or out.left:
            await asyncio.sleep(0)
        ending.cancel()
        relay.audio_answer = 503
        opening = started(link, Voice(), relay.resume)
        for seconds, over in ((0.5, 0), (0.7, 3), (8.2, 3), (0.7, 4)):
            await later(seconds)
            assert failing.done() + lost.done() + ending.done() + opening.done() == over
            if over or not blocked:
                release.set()
            ending.cancel()
        assert (ending.cancelled(), opening.result()) == (True, "again")
        assert failing.exception() is wrong
        assert lost.result() == "again" and not running_tasks()
        for _ in range(3):
            (wire := (await relay.taken.get())[1]).resume_reading()
            while not wire.is_closing():
                await asyncio.sleep(0)

    release, send = asyncio.Event(), Writer.send_frame
    with patch.object(Writer, "send_frame", delayed):
        played(said, 15)
