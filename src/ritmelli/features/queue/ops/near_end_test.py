from dataclasses import replace

import pytest

from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.near_end import STREAM_DROPPED, near_end
from ritmelli.features.queue.ops.retry import retry
from ritmelli.features.queue.ops.retry_test import DROPPED
from ritmelli.kernel import State


def test_ten_milliseconds_before_the_cutoff_is_early() -> None:
    assert not near_end(300.0 - STREAM_DROPPED - 0.01, 300.0)


@pytest.mark.parametrize("offset", [-1, 0, 1])
def test_only_a_frame_short_of_the_fractional_cutoff_retries(offset: int) -> None:
    track = replace(DROPPED, duration=67.01)
    start = State().put(PlaybackState(track, "playing"))
    seconds = 60 + (96480 + offset) / 48000
    assert near_end(seconds, track.duration) == (offset >= 0)
    assert (retry(start, seconds) is not None) == (offset < 0)
