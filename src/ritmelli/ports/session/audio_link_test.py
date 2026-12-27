import asyncio
import ssl
from asyncio import StreamReader, StreamWriter
from collections.abc import Awaitable, Callable
from typing import Any, get_args, override
from unittest.mock import AsyncMock

import pytest
from aiohttp import ClientConnectionResetError, ClientWebSocketResponse, WSMsgType, web
from aiohttp.http import WebSocketWriter
from aiohttp.test_utils import TestClient

from ritmelli.ports.session import audio_link, relay_test
from ritmelli.ports.session.audio_link import TURNS_PER_PING, After, AudioLink
from ritmelli.ports.session.outbound import Outbound
from ritmelli.ports.session.outbound_test import TLS
from ritmelli.ports.session.relay_test import LIMITS, Held, Relay, block, framed, stamp

type Running = asyncio.Task[After]

SOUND, _, PART = framed("audio_from_pc")


class Voice:
    """Gives each message once, then nothing. An error in its place is raised."""

    def __init__(self, *messages: bytes | Exception) -> None:
        self.left, self.spent = [*messages], asyncio.Event()
        self.steps: list[object] = []

    def part(self) -> bytes:
        self.steps.append("part")
        return PART

    def due(self) -> bytes:
        if not self.left:
            self.spent.set()
            return b""
        asyncio.get_running_loop().call_soon(self.steps.append, "turn")
        message = self.left.pop(0)
        if isinstance(message, Exception):
            raise message
        return message

    async def halted(self) -> int:
        before = 0
        while len(self.left) != before:
            before = len(self.left)
            await asyncio.sleep(0.02)
        assert before
        return before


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
        await self.reads.wait()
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


def started(link: AudioLink, voice: Voice, resume: str) -> Running:
    run = link.run(resume, voice, lambda: voice.steps.append("opened"))
    return asyncio.create_task(run)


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
    seen: list[float] = []

    async def passed(seconds: float) -> None:
        seen.append(seconds)
        await asyncio.sleep(0)

    monkeypatch.setattr(audio_link, "sleep", passed)
    return seen


def test_each_message_leaves_whole_in_the_step_it_was_due_and_a_part_is_the_last(
    monkeypatch: pytest.MonkeyPatch, waited: list[float]
) -> None:
    async def said(link: AudioLink, relay: Slow) -> None:
        async def seen(
            writer: WebSocketWriter, message: bytes, opcode: int, compress: int = 0
        ) -> None:
            if writer.use_mask:
                voice.steps.append(message or opcode)
            await send(writer, message, opcode, compress)
            if message == whole:
                await later(3600)

        send = WebSocketWriter.send_frame
        monkeypatch.setattr(WebSocketWriter, "send_frame", seen)
        relay.reads.set()
        loud = [block(2400 * i, 2400) for i in range(13)] + [block(31_200, 1442)]
        whole, still = b"".join(loud), [stamp(32_882)] * 100
        assert len(whole) == LIMITS["audio_message_bytes"]
        sent = [b"", stamp(0), whole, PART + block(32_642, 240), *still]
        running = started(link, voice := Voice(*sent), relay.resume)
        await voice.spent.wait()
        running.cancel()
        await asyncio.wait((running, asyncio.create_task(relay.ended.get())))
        steps: list[object] = ["opened"]
        for turn, each in enumerate(sent):
            steps += [b"heard"] * (turn % TURNS_PER_PING == 0)
            steps += [each, "turn"] if each else ["turn"]
            steps += [WSMsgType.PING] * (each == whole)
        assert voice.steps == [*steps, "part", PART, (1000).to_bytes(2)]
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
        assert given == set(get_args(After))
        assert relay.resume not in "".join([caplog.text, *capfd.readouterr()])

    given, greetings = set[After](), list[bytes]()
    caplog.set_level("DEBUG")
    played(said, 5)


def test_a_relay_that_stops_reading_stops_the_sound_and_the_link_can_still_end(
    waited: list[float],
) -> None:
    async def stuck(link: AudioLink, relay: Slow) -> tuple[Running, Voice, Held]:
        waited.clear()
        running = started(link, voice := Voice(*[stamp(0)] * 1000), relay.resume)
        await voice.halted()
        held = await relay.taken.get()
        await held[0].send_str("later")
        await held[0].send_bytes(SOUND)
        await asyncio.gather(held[0].ping(), held[0].pong())
        await later(12)
        await voice.halted()
        assert 0.5 < sum(waited) < 1.01
        return running, voice, held

    async def lost(link: AudioLink, relay: Slow) -> None:
        running, _, (_, transport) = await stuck(link, relay)
        transport.abort()
        assert await running == "again"

    async def silent(link: AudioLink, relay: Slow) -> None:
        running, *_ = await stuck(link, relay)
        await later(4)
        assert not running.done()
        await later(1)
        assert running.result() == "again"

    async def left(link: AudioLink, relay: Slow) -> None:
        running, voice, (_, transport) = await stuck(link, relay)
        before = len(voice.left)
        relay.reads.set()
        while len(voice.left) == before:
            await asyncio.sleep(0)
        transport.pause_reading()
        before = await voice.halted()
        asyncio.get_running_loop().call_soon(transport.resume_reading)
        running.cancel()
        await asyncio.wait((running,))
        assert len(voice.left) == before >= 900
        assert relay.frames == [stamp(0)] * (1000 - before) + [PART]

    for said in (lost, silent, left):
        played(said, 20)


def test_what_the_relay_says_is_ignored_and_a_long_message_closes_the_link(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def hung_up(writer: WebSocketWriter, code: int, message: bytes) -> None:
        if writer.use_mask:
            raise ClientConnectionResetError
        await close(writer, code, message)

    async def said(link: AudioLink, relay: Slow) -> None:
        relay.reads.set()
        running = started(link, Voice(), relay.resume)
        socket, _ = await relay.taken.get()
        await socket.send_bytes(bytes(1025))
        assert await running == "again"
        running = started(link, Voice(), relay.resume)
        socket, _ = await relay.taken.get()
        await socket.send_bytes(bytes(1024))
        await socket.ping(b"there")
        monkeypatch.setattr(WebSocketWriter, "close", hung_up)
        await socket.close(code=4400)
        assert await running == "never"

    monkeypatch.setattr(ClientWebSocketResponse, "pong", pong := AsyncMock())
    close = WebSocketWriter.close
    played(said, 5)
    pong.assert_awaited_once_with(b"there")


def test_an_error_of_the_voice_ends_the_link_and_is_raised() -> None:
    async def said(link: AudioLink, relay: Slow) -> None:
        relay.reads.set()
        for times, wrong in enumerate((ZeroDivisionError(), OSError(22, "lost")), 1):
            with pytest.raises(type(wrong)):
                await started(link, Voice(SOUND, wrong), relay.resume)
            socket = await relay.ended.get()
            assert (relay.frames, socket.close_code) == ([SOUND, PART] * times, 1000)

    played(said, 5)


def test_a_relay_that_never_answers_holds_neither_the_start_nor_the_end() -> None:
    async def said(link: AudioLink, relay: Slow) -> None:
        failing = started(link, Voice(wrong := ZeroDivisionError()), relay.resume)
        ending = started(link, voice := Voice(SOUND), relay.resume)
        await voice.spent.wait()
        ending.cancel()
        relay.audio_answer = 503
        opening = started(link, Voice(), relay.resume)
        for seconds, over in ((0.5, 0), (0.7, 2), (8.2, 2), (0.7, 3)):
            await later(seconds)
            assert failing.done() + ending.done() + opening.done() == over
        assert (ending.cancelled(), opening.result()) == (True, "again")
        assert failing.exception() is wrong

    played(said, 15)
