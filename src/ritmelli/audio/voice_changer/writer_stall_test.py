import math
from time import sleep

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio.voice_changer.tuning import BATCH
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


def test_a_converter_stuck_on_the_second_batch_turns_the_track_off_after_1_s() -> None:
    track = FakeVoiceTrack(chunks(ramp(30 * int(BATCH)), READ), 48000, reader=True)
    converter = Paced(track, {1: STUCK})
    writer, _ = run(track, converter, 400)
    second_batch = math.ceil(2 * BATCH / READ)
    assert writer.error == "stalled"
    assert track.switched[-1] == (second_batch + TICKS_PER_S, False)
    assert converter.in_daemon


class StandsStill(Paced):
    def convert(self, batch: NDArray[np.float32]) -> NDArray[np.float32]:
        if not self.entered:
            return super().convert(batch)
        self.track.until = STUCK
        self.track.count()
        while not self.track.left:
            sleep(0.001)
        return batch


def test_a_stuck_conversion_tells_once_the_function_it_stands_in(
    recorded: Told,
) -> None:
    track = FakeVoiceTrack(chunks(ramp(4 * int(BATCH)), READ), 48000, reader=True)
    run(track, StandsStill(track, {}), 400)
    [told] = recorded
    assert (told["kind"], told["code"]) == ("stall", "stall.convert")
    assert (told["opens"], told["numbers"]) == (False, {"seconds": 1.0})
    stuck = told["threads"][0]
    last = stuck["frames"][-1]
    file = "audio/voice_changer/writer_stall_test.py"
    assert (last["file"], last["function"]) == (file, "convert")
    assert stuck["stuck"]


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
