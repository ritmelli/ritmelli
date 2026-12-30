import asyncio
from contextlib import AbstractContextManager
from unittest.mock import patch

from aiohttp.http import WebSocketWriter as Writer

from ritmelli.ports.session.audio_link import (
    HEARTBEAT_S,
    TURNS_PER_PING,
    After,
    AudioLink,
)
from ritmelli.ports.session.audio_link_test import (
    HEARD,
    PART,
    REFUSAL,
    SOUND,
    Slow,
    Voice,
    later,
    played,
    running_tasks,
)
from ritmelli.ports.session.audio_link_test import waited as waited
from ritmelli.ports.session.relay_test import stamp

type Stuck = tuple[asyncio.Task[After], Voice, asyncio.Transport]
TURNS = int(TURNS_PER_PING)


async def halted(voice: Voice, left: int) -> None:
    async with asyncio.timeout(5):
        while len(voice.left) > left:
            await asyncio.sleep(0)
        await asyncio.sleep(0.02)
    assert len(voice.left) == left


def frozen() -> AbstractContextManager[object]:
    now = (loop := asyncio.get_running_loop()).time()
    return patch.object(loop, "time", lambda: now)


async def stuck(link: AudioLink, relay: Slow) -> Stuck:
    voice = Voice(*[stamp(0)] * 3 * TURNS)
    running = voice.start(link, relay.resume)
    socket, wire = await relay.taken.get()
    await halted(voice, 2 * TURNS)
    await socket.send_str("later")
    await socket.send_bytes(SOUND)
    await asyncio.gather(socket.ping(), socket.pong())
    await halted(voice, 2 * TURNS)
    await later(HEARTBEAT_S + 2)
    await halted(voice, 2 * TURNS)
    await socket.pong(b"heard")
    await halted(voice, TURNS + 1)
    return running, voice, wire


def test_only_the_answer_to_its_ping_lets_the_sound_of_one_more_second_out() -> None:
    async def said(link: AudioLink, relay: Slow) -> None:
        for last, after in (
            (b"", "again"),
            (REFUSAL, "never"),
            (HEARD + REFUSAL, "never"),
        ):
            running, voice, wire = await stuck(link, relay)
            wire.write(last) if last else wire.abort()
            assert await running == after and len(voice.left) == 51

    played(said, 40)


def test_a_stalled_link_ends_when_the_relay_stays_silent_or_on_a_cancel() -> None:
    async def said(link: AudioLink, relay: Slow) -> None:
        running, *_ = await stuck(link, relay)
        with frozen():
            await later(HEARTBEAT_S + 1)
            await later(HEARTBEAT_S / 2 - 1)
            assert not running.done()
            await later(2)
            assert running.done() and await running == "again"
        running, voice, _ = await stuck(link, relay)
        with frozen():
            running.cancel()
            await later(0)
            for seconds, over in ((0.5, False), (0.6, True)):
                await later(seconds)
                assert running.done() == over and len(voice.left) == TURNS + 1
        assert running.cancelled() and not running_tasks()

    played(said, 35)


def test_a_cancel_around_the_answer_to_a_ping_asks_for_no_more_sound() -> None:
    async def noted(ws: Writer, data: bytes, opcode: int, compress: int = 0) -> None:
        if ws.use_mask and data == b"heard":
            pinged.append(ws)
        await send(ws, data, opcode, compress)

    @patch.object(Writer, "send_frame", noted)
    async def said(link: AudioLink, relay: Slow) -> None:
        sent = [stamp(0)] * (TURNS + 10)
        for answer, passes in ((b"", 0), *((HEARD, n) for n in range(6))):
            relay.reads.clear()
            running = (voice := Voice(*sent)).start(link, relay.resume)
            await halted(voice, 10)
            pinged[-1].protocol.data_received(answer)
            for _ in range(passes):
                await asyncio.sleep(0)
            left = len(voice.left)
            running.cancel()
            relay.reads.set()
            await asyncio.wait((running,))
            assert running.cancelled() and not running_tasks()
            assert (await relay.ended.get()).close_code == 1000
            assert len(voice.left) == left
            assert relay.frames == [*sent[left:], PART]
            relay.frames.clear()

    pinged, send = list[Writer](), Writer.send_frame
    played(said, 5)
