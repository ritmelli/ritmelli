import asyncio
import ssl
from asyncio import StreamReader, StreamWriter
from collections.abc import Awaitable, Callable
from itertools import product
from typing import Any, get_args, override
from unittest.mock import AsyncMock, patch

import pytest
from aiohttp import ClientError, ClientWebSocketResponse, WSMsgType, web
from aiohttp.http import WebSocketWriter
from aiohttp.test_utils import TestClient

from ritmelli.ports.session import audio_link, relay_test
from ritmelli.ports.session.audio_link import TURNS_PER_PING, After, AudioLink
from ritmelli.ports.session.outbound import Outbound
from ritmelli.ports.session.outbound_test import TLS
from ritmelli.ports.session.relay_test import LIMITS, Held, Relay, block, framed, stamp

_, _, PART = framed("audio_from_pc")
REFUSAL = b"\x88\2" + (4400).to_bytes(2)


class Voice:
    """Gives each message once, then nothing. An error in its place is raised."""

    def __init__(self, *messages: bytes | Exception) -> None:
        self.left, self.last = [*messages], PART
        self.steps: list[object] = []

    def part(self) -> bytes:
        self.steps.append("part")
        return self.last

    def due(self) -> bytes:
        if not self.left:
            return b""
        asyncio.get_running_loop().call_soon(self.steps.append, "turn")
        message = self.left.pop(0)
        if isinstance(message, Exception):
            raise message
        return message


class Slow(Relay):
    """Reads the audio, and answers what comes in it, only once `reads` is set."""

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
    loop = asyncio.get_running_loop()
    clock = loop.time
    loop.time = lambda: clock() + seconds
    for _ in range(50):
        await asyncio.sleep(0)


@pytest.fixture(autouse=True)
def waited(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    async def passed(seconds: float) -> None:
        seen.append(seconds)
        await asyncio.sleep(0)

    seen: list[float] = []
    monkeypatch.setattr(audio_link, "sleep", passed)
    return seen


def test_each_message_leaves_whole_in_the_step_it_was_due_and_a_part_is_the_last(
    monkeypatch: pytest.MonkeyPatch, waited: list[float]
) -> None:
    async def said(link: AudioLink, relay: Slow) -> None:
        async def seen(
            writer: WebSocketWriter, message: bytes, opcode: int, compress: int = 0
        ) -> None:
            if writer.use_mask and message == b"heard":
                pinged.append(len(voice.left))
            elif writer.use_mask:
                voice.steps.append(message or opcode)
            await send(writer, message, opcode, compress)
            if message == whole:
                await later(3600)

        send, pinged = WebSocketWriter.send_frame, list[int]()
        monkeypatch.setattr(WebSocketWriter, "send_frame", seen)
        relay.reads.set()
        loud = [block(2400 * i, 2400) for i in range(13)] + [block(31_200, 1442)]
        whole, still = b"".join(loud), [stamp(32_882)] * 100
        assert len(whole) == LIMITS["audio_message_bytes"]
        sent = [b"", stamp(0), whole, PART + block(32_642, 240), *still]
        running = started(link, voice := Voice(*sent), relay.resume)
        while voice.left:
            await asyncio.sleep(0)
        running.cancel()
        await asyncio.wait((running,))
        steps: list[object] = ["opened"]
        for each in sent:
            steps += [each, "turn"] if each else ["turn"]
            steps += [WSMsgType.PING] * (each == whole)
        assert voice.steps == [*steps, "part", PART, (1000).to_bytes(2)]
        assert pinged == [*range(len(sent), 0, -int(TURNS_PER_PING))]
        assert running.cancelled() and b"".join(relay.frames) == b"".join(sent) + PART
        asked = relay.requests[-1]
        shown = [name for name, each in asked.headers.items() if relay.resume in each]
        assert (asked.query_string, shown) == ("", ["Authorization"])
        assert "Sec-WebSocket-Extensions" not in asked.headers

    played(said, 3605)
    assert 0 < min(waited) <= max(waited) < LIMITS["audio_time_every_ms"] / 1000


def test_each_answer_of_the_relay_says_when_to_open_again_and_none_shows_the_resume(
    caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    async def said(link: AudioLink, relay: Slow) -> None:
        async def told(by: AudioLink = link) -> tuple[After, list[object]]:
            given.add(after := await started(by, voice := Voice(), relay.resume))
            return after, voice.steps

        async def hang_up(reader: StreamReader, writer: StreamWriter) -> None:
            greetings.append(await reader.read(65536))
            writer.close()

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
    played(said, 5)


@patch.object(ClientWebSocketResponse, "pong", AsyncMock(side_effect=ClientError))
def test_the_voice_stops_and_the_end_is_whole(caplog: pytest.LogCaptureFixture) -> None:
    async def said(link: AudioLink, relay: Slow) -> None:
        relay.reads.set()
        wrongs = (), (ZeroDivisionError(),), (OSError(22, "lost"),)
        for given, cancels, every, wrong in product(range(3), range(9), (0, 1), wrongs):
            left = cancels = cancels or int(not wrong)
            voice = Voice(*[stamp(0)] * given, *wrong, stamp(0))
            running = started(link, voice, relay.resume)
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
            assert (relay.frames, len(voice.left)) == ([stamp(0)] * given + [PART], 1)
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


def test_what_the_relay_says_is_ignored_and_a_long_message_closes_the_link(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def said(link: AudioLink, relay: Slow) -> None:
        hung_up = AsyncMock(side_effect=ClientError)
        monkeypatch.setattr(WebSocketWriter, "close", hung_up)
        for sound, last, after in (
            (stamp(0), b"\x82\x7e\4\1" + bytes(1025), "again"),
            (stamp(0), b"", "again"),
            (stamp(0), REFUSAL, "never"),
            (bytes(9_000_000), REFUSAL, "never"),
        ):
            running = started(link, voice := Voice(*[sound] * 9000), relay.resume)
            socket, transport = await relay.taken.get()
            await socket.send_str("later")
            await socket.send_bytes(bytes(1024))
            await asyncio.sleep(0.02)
            transport.write(last) if last else transport.abort()
            assert await running == after and voice.left

    played(said, 5)


def test_a_relay_that_never_answers_holds_neither_the_start_nor_the_end() -> None:
    async def said(link: AudioLink, relay: Slow) -> None:
        failing = started(link, Voice(wrong := ZeroDivisionError()), relay.resume)
        lost = started(link, Voice(TimeoutError()), relay.resume)
        ending = started(link, voice := Voice(stamp(0)), relay.resume)
        voice.last = PART * 10**6
        while voice.left or relay.taken.qsize() < 3:
            await asyncio.sleep(0)
        ending.cancel()
        relay.audio_answer = 503
        opening = started(link, Voice(), relay.resume)
        for seconds, over in ((0.5, 0), (0.7, 3), (8.2, 3), (0.7, 4)):
            await later(seconds)
            assert failing.done() + lost.done() + ending.done() + opening.done() == over
            ending.cancel()
        assert (ending.cancelled(), opening.result()) == (True, "again")
        assert failing.exception() is wrong
        assert lost.result() == "again" and not running_tasks()
        for _ in range(3):
            (wire := (await relay.taken.get())[1]).resume_reading()
            while not wire.is_closing():
                await asyncio.sleep(0)

    played(said, 15)
