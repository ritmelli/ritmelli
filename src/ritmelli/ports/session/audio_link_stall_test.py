import asyncio
from itertools import product
from unittest.mock import AsyncMock

import pytest
from aiohttp import ClientConnectionResetError, ClientWebSocketResponse, WSMessage

from ritmelli.ports.session.audio_link import TURNS_PER_PING, After, AudioLink
from ritmelli.ports.session.audio_link_test import (
    PART,
    REFUSAL,
    Slow,
    Voice,
    later,
    played,
    running_tasks,
    started,
)
from ritmelli.ports.session.audio_link_test import waited as waited
from ritmelli.ports.session.relay_test import Held, framed, stamp

type Running = asyncio.Task[After]

SOUND, *_ = framed("audio_from_pc")


@pytest.fixture
def answered(monkeypatch: pytest.MonkeyPatch) -> asyncio.Event:
    """Set when the link reads the answer to its ping, before it acts on it."""

    async def received(
        socket: ClientWebSocketResponse, timeout: float | None = None
    ) -> WSMessage:
        message = await receive(socket, timeout)
        if message.data == b"heard":
            answer.set()
        return message

    receive, answer = ClientWebSocketResponse.receive, asyncio.Event()
    monkeypatch.setattr(ClientWebSocketResponse, "receive", received)
    return answer


async def halted(voice: Voice) -> int:
    before = 0
    while len(voice.left) != before:
        before = len(voice.left)
        await asyncio.sleep(0.02)
    assert before
    return before


def test_a_relay_that_stops_reading_stops_the_sound_and_the_link_can_still_end(
    waited: list[float], answered: asyncio.Event
) -> None:
    async def stuck(link: AudioLink, relay: Slow) -> tuple[Running, Voice, Held]:
        waited.clear()
        running = started(link, voice := Voice(*[stamp(0)] * 1000), relay.resume)
        await halted(voice)
        held = await relay.taken.get()
        await held[0].send_str("later")
        await held[0].send_bytes(SOUND)
        await asyncio.gather(held[0].ping(), held[0].pong())
        await later(12)
        await halted(voice)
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

    async def cancelled(link: AudioLink, relay: Slow) -> None:
        running, voice, _ = await stuck(link, relay)
        running.cancel()
        await later(0.5)
        assert not running.done()
        await later(0.7)
        assert running.cancelled() and len(voice.left) == 950

    async def left(link: AudioLink, relay: Slow) -> None:
        running, voice, (_, transport) = await stuck(link, relay)
        relay.reads.set()
        await answered.wait()
        transport.pause_reading()
        before = await halted(voice)
        asyncio.get_running_loop().call_soon(transport.resume_reading)
        running.cancel()
        await asyncio.wait((running,))
        assert len(voice.left) == before >= 900
        assert relay.frames == [stamp(0)] * (1000 - before) + [PART]

    for said in (lost, silent, cancelled, left):
        played(said, 20)


def test_a_cancel_as_a_stall_ends_asks_for_no_more_sound(
    answered: asyncio.Event,
) -> None:
    async def said(link: AudioLink, relay: Slow) -> None:
        sent = [stamp(0)] * int(TURNS_PER_PING)
        for passes, cancels in product(range(2), (1, 9)):
            relay.reads.clear()
            running = started(link, voice := Voice(*sent, stamp(0)), relay.resume)
            while len(voice.left) > 1:
                await asyncio.sleep(0)
            answered.clear()
            relay.reads.set()
            await answered.wait()
            for _ in range(passes):
                await asyncio.sleep(0)
            for _ in range(cancels):
                running.cancel()
                await asyncio.sleep(0)
            await asyncio.wait((running,))
            assert running.cancelled() and not running_tasks()
            assert (relay.frames, len(voice.left)) == ([*sent, PART], 1)
            assert (await relay.ended.get()).close_code == 1000
            relay.frames.clear()

    played(said, 5)


def test_a_ping_of_the_relay_is_answered_and_hides_no_refusal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def said(link: AudioLink, relay: Slow) -> None:
        running = started(link, voice := Voice(*[stamp(0)] * 1000), relay.resume)
        (await relay.taken.get())[1].write(b"\x89\5there" + REFUSAL)
        assert await running == "never" and voice.left

    pong = AsyncMock(side_effect=ClientConnectionResetError)
    monkeypatch.setattr(ClientWebSocketResponse, "pong", pong)
    played(said, 5)
    pong.assert_awaited_once_with(b"there")
