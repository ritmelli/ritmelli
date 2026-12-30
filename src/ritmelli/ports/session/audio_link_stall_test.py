import asyncio
from itertools import product
from unittest.mock import patch

from aiohttp.http import WebSocketWriter as Writer

from ritmelli.ports.session.audio_link import After, AudioLink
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


async def halted(voice: Voice, left: int) -> None:
    async with asyncio.timeout(5):
        while len(voice.left) > left:
            await asyncio.sleep(0)
        await asyncio.sleep(0.02)
    assert len(voice.left) == left


async def stuck(link: AudioLink, relay: Slow) -> Stuck:
    running = (voice := Voice(*[stamp(0)] * 1000)).start(link, relay.resume)
    socket, wire = await relay.taken.get()
    await halted(voice, 950)
    await socket.send_str("later")
    await socket.send_bytes(SOUND)
    await asyncio.gather(socket.ping(), socket.pong())
    await halted(voice, 950)
    await later(12)
    await halted(voice, 950)
    await socket.pong(b"heard")
    await halted(voice, 901)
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
            assert await running == after and len(voice.left) == 901

    played(said, 40)


def test_a_stalled_link_ends_when_the_relay_stays_silent_or_on_a_cancel() -> None:
    async def said(link: AudioLink, relay: Slow) -> None:
        running, *_ = await stuck(link, relay)
        await later(11)
        await later(4)
        assert not running.done()
        await later(1)
        assert await running == "again"
        running, voice, _ = await stuck(link, relay)
        running.cancel()
        for seconds, over in ((0.5, False), (0.6, True)):
            await halted(voice, 901)
            await later(seconds)
            await halted(voice, 901)
            assert running.done() == over
        assert running.cancelled() and not running_tasks()

    played(said, 45)


def test_a_cancel_around_the_answer_to_a_ping_asks_for_no_more_sound() -> None:
    async def noted(ws: Writer, data: bytes, opcode: int, compress: int = 0) -> None:
        if ws.use_mask and data == b"heard":
            pinged.append(ws)
        await send(ws, data, opcode, compress)

    @patch.object(Writer, "send_frame", noted)
    async def said(link: AudioLink, relay: Slow) -> None:
        for answer, passes, cancels in product((b"", HEARD), range(6), (1, 9)):
            relay.reads.clear()
            running = (voice := Voice(*[stamp(0)] * 60)).start(link, relay.resume)
            await halted(voice, 10)
            pinged[-1].protocol.data_received(answer)
            for _ in range(passes):
                await asyncio.sleep(0)
            left = len(voice.left)
            for _ in range(cancels):
                running.cancel()
                await asyncio.sleep(0)
            relay.reads.set()
            await asyncio.wait((running,))
            assert running.cancelled() and not running_tasks()
            assert (await relay.ended.get()).close_code == 1000
            assert len(voice.left) == left
            assert relay.frames == [stamp(0)] * (60 - left) + [PART]
            relay.frames.clear()

    pinged, send = list[Writer](), Writer.send_frame
    played(said, 5)
