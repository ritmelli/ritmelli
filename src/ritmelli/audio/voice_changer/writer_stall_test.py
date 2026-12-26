import math

import numpy as np
import pytest

from ritmelli.audio.voice_changer.tuning import BATCH, STALL_S
from ritmelli.audio.voice_changer.writer_test import (
    CUSHION_FRAMES,
    EMPTY,
    READ,
    TICKS_PER_S,
    FakeVoiceTrack,
    Paced,
    chunks,
    late_by_a_frame,
    ramp,
    run,
)
from ritmelli.diagnostics.calls_test import Told

STUCK = 10**6
pytestmark = pytest.mark.timeout(5)


def test_a_converter_stuck_on_the_second_batch_turns_the_track_off_and_tells_where(
    recorded: Told,
) -> None:
    track = FakeVoiceTrack(chunks(ramp(30 * int(BATCH)), READ), 48000, reader=True)
    converter = Paced(track, {1: STUCK})
    writer, _ = run(track, converter, 400)
    second_batch = math.ceil(2 * BATCH / READ)
    stall_ticks = round(STALL_S * TICKS_PER_S)
    assert writer.error == "stalled"
    assert track.switched[-1] == (second_batch + stall_ticks, False)
    assert converter.in_daemon
    [told] = recorded
    assert (told["code"], told["opens"]) == ("stall.convert", False)
    assert told["numbers"] == {"seconds": STALL_S}
    stuck = told["threads"][0]
    assert stuck["stuck"]
    assert "convert" in [each["function"] for each in stuck["frames"]]


def test_a_raw_voice_at_rate_0_goes_in_as_48_khz() -> None:
    voice = ramp(2 * int(BATCH))
    track = FakeVoiceTrack(chunks(voice, READ), 0, reader=False)
    writer, _ = run(track, Paced(track, {}), 64)
    assert (writer.error, writer.stats.mic_rate) == (None, 0)
    cushion = np.zeros(CUSHION_FRAMES, np.float32)
    assert np.array_equal(track.written, np.concatenate((cushion, voice)))


def test_a_pause_past_1_s_keeps_the_track_on_and_a_ready_batch_resets_1_s() -> None:
    voice = ramp(4 * int(BATCH))
    half = 2 * int(BATCH)
    pause = [EMPTY] * (TICKS_PER_S + 32)
    track = FakeVoiceTrack(
        chunks(voice[:half], READ) + pause + chunks(voice[half:], READ),
        48000,
        reader=True,
    )
    writer, _ = run(track, Paced(track, {2: 64, 3: 96}), 380)
    assert writer.error is None
    first, last = track.switched
    assert (first[1], last) == (True, (380, False))
    cushion = np.zeros(CUSHION_FRAMES, np.float32)
    assert np.array_equal(
        track.written, np.concatenate((cushion, late_by_a_frame(voice)))
    )
