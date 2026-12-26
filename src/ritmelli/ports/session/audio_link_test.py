import asyncio
import logging
from collections.abc import Awaitable, Callable
from socket import create_server
from typing import override
from unittest.mock import AsyncMock

import aiohttp
import pytest
from aiohttp import ClientWebSocketResponse
from aiohttp.http import WebSocketWriter
from aiohttp.test_utils import TestClient

from ritmelli.ports.session import audio_link
from ritmelli.ports.session.audio_link import After, AudioLink
from ritmelli.ports.session.outbound import Outbound
from ritmelli.ports.session.outbound_test import TLS
from ritmelli.ports.session.relay_test import (
    AGAIN,
    AUDIO,
    LIMITS,
    Held,
    Relay,
    block,
    framed,
    linked,
    stamp,
)

type Running = asyncio.Task[After]

SOUND, _, PART = framed("audio_from_pc")


class Voice:
    """Gives each message once, then nothing. An error in its place is raised."""

    def __init__(self, *messages: bytes | Exception) -> None:
        self.left = [*messages]
        self.steps: list[object] = []
        self.spent = asyncio.Event()

    def opened(self) -> None:
        self.steps.append("opened")

    def part(self) -> bytes:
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


class Slow(Relay):
    """Reads the audio, and answers what comes in it, only once `reads` is set."""

    def __init__(self) -> None:
        super().__init__()
        self.reads = asyncio.Event()
        self.taken = asyncio.Queue[Held]()

    @override
    async def listen(self, held: Held) -> None:
        self.taken.put_nowait(held)
        await self.reads.wait()
        await super().listen(held)


def played(said: Callable[[AudioLink, Slow], Awaitable[None]], /) -> None:
    async def served() -> None:
        async with TestClient(relay := Slow()) as pc, Outbound(TLS).opened() as session:
            await linked(relay, pc)
            try:
                await said(AudioLink(str(relay.make_url("/").origin()), session), relay)
            finally:
                relay.reads.set()

    asyncio.run(asyncio.wait_for(served(), 5))


def started(link: AudioLink, voice: Voice, resume: str) -> Running:
    return asyncio.create_task(link.run(resume, voice, voice.opened))


async def stopped(running: Running) -> None:
    running.cancel()
    with pytest.raises(asyncio.CancelledError):
        await running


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
        async def seen(socket: ClientWebSocketResponse, data: bytes, /) -> None:
            voice.steps.append(data)
            await send(socket, data)

        send = ClientWebSocketResponse.send_bytes
        monkeypatch.setattr(ClientWebSocketResponse, "send_bytes", seen)
        relay.reads.set()
        loud = [block(2400 * i, 2400) for i in range(13)] + [block(31_200, 1442)]
        whole, still = b"".join(loud), [stamp(32_882)] * 100
        assert len(whole) == LIMITS["audio_message_bytes"]
        sent = [stamp(0), whole, PART + block(32_642, 240), *still]
        running = started(link, voice := Voice(b"", *sent), relay.resume)
        await voice.spent.wait()
        await stopped(running)
        steps = [step for each in sent for step in (each, "turn")]
        assert voice.steps == ["opened", "turn", *steps, PART]
        assert b"".join(relay.frames) == b"".join(sent) + PART
        assert relay.requests[-1].path_qs == AUDIO
        assert "Sec-WebSocket-Extensions" not in relay.requests[-1].headers

    played(said)
    assert 0 < min(waited) <= max(waited) < LIMITS["audio_time_every_ms"] / 1000


def test_each_answer_of_the_relay_says_when_to_open_again_and_no_log_has_the_resume(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def said(link: AudioLink, relay: Slow) -> None:
        async def told(resume: str) -> tuple[After, list[object]]:
            return await started(link, voice := Voice(), resume), voice.steps

        relay.reads.set()
        for relay.audio_answer, after in ((401, "next_link"), (429, "again")):
            assert await told(relay.resume) == (after, [])
        for code, after in ((1001, "again"), (1013, "again"), (4400, "never")):
            relay.audio_answer = code
            assert await told(relay.resume) == (after, ["opened"])
        relay.audio_answer = 0
        assert await told(AGAIN["resume"]) == ("next_link", [])
        relay.redirect = "http://127.0.0.1:1/elsewhere"
        assert await told(relay.resume) == ("again", [])
        assert relay.resume not in caplog.text

    caplog.set_level(logging.DEBUG)
    played(said)


def test_a_relay_that_stops_reading_stops_the_sound_and_the_link_can_still_end(
    waited: list[float],
) -> None:
    async def halted(voice: Voice) -> None:
        before = 0
        while len(voice.left) != before:
            before = len(voice.left)
            await asyncio.sleep(0.02)
        assert voice.left

    async def stuck(link: AudioLink, relay: Slow) -> tuple[Running, Voice, Held]:
        waited.clear()
        running = started(link, voice := Voice(*[stamp(0)] * 1000), relay.resume)
        await halted(voice)
        held = await relay.taken.get()
        await held[0].send_str("later")
        await halted(voice)
        assert 0.5 < sum(waited) < 1.01
        return running, voice, held

    async def lost(link: AudioLink, relay: Slow) -> None:
        running, _, (_, transport) = await stuck(link, relay)
        transport.abort()
        assert await running == "again"

    async def left(link: AudioLink, relay: Slow) -> None:
        running, voice, (_, transport) = await stuck(link, relay)
        before = len(voice.left)
        relay.reads.set()
        while len(voice.left) == before:
            await asyncio.sleep(0)
        transport.pause_reading()
        await halted(voice)
        asyncio.get_running_loop().call_soon(transport.resume_reading)
        await stopped(running)
        assert relay.frames == [stamp(0)] * (1000 - len(voice.left)) + [PART]

    for said in (lost, left):
        played(said)


def test_what_the_relay_says_is_ignored_and_a_long_message_closes_the_link(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def hung_up(writer: WebSocketWriter, code: int, message: bytes) -> None:
        if writer.use_mask:
            raise aiohttp.ClientConnectionResetError
        await close(writer, code, message)

    async def said(link: AudioLink, relay: Slow) -> None:
        relay.reads.set()
        running = started(link, Voice(), relay.resume)
        socket, _ = await relay.taken.get()
        await socket.send_bytes(bytes(1025))
        assert await running == "again"
        running = started(link, Voice(), relay.resume)
        socket, _ = await relay.taken.get()
        await socket.send_str("later")
        await socket.send_bytes(bytes(1024))
        await socket.ping(b"there")
        monkeypatch.setattr(WebSocketWriter, "close", hung_up)
        await socket.close(code=4400)
        assert await running == "never"

    monkeypatch.setattr(ClientWebSocketResponse, "pong", pong := AsyncMock())
    close = WebSocketWriter.close
    played(said)
    pong.assert_awaited_once_with(b"there")


def test_an_error_of_the_voice_ends_the_link_and_is_raised() -> None:
    async def said(link: AudioLink, relay: Slow) -> None:
        relay.reads.set()
        with pytest.raises(ZeroDivisionError):
            await started(link, Voice(SOUND, ZeroDivisionError()), relay.resume)
        socket, _ = await relay.taken.get()
        assert (relay.frames, socket.close_code) == ([SOUND, PART], 1000)

    played(said)


def test_a_relay_that_never_answers_holds_neither_the_start_nor_the_end(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    limits: list[float] = []
    real = asyncio.timeout

    def soon(delay: float | None) -> asyncio.Timeout:
        limits.append(delay or 0)
        return real(delay and delay / 100)

    async def said(link: AudioLink, relay: Slow) -> None:
        running = started(link, voice := Voice(SOUND), relay.resume)
        await voice.spent.wait()
        monkeypatch.setattr(asyncio, "timeout", soon)
        await stopped(running)
        assert 0 < limits[0] < 2
        limits.clear()
        with create_server(("127.0.0.1", 0)) as quiet:
            address = f"http://127.0.0.1:{quiet.getsockname()[1]}"
            async with Outbound(TLS).opened() as session:
                assert await started(AudioLink(address, session), voice, "") == "again"
        assert 5 < limits[0] < 11

    played(said)
