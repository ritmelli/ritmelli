import pytest

from ritmelli.audio.messages import BLOCK
from ritmelli.audio.ring_test import text as text
from ritmelli.audio.sound_dropped_test import check_transition
from ritmelli.features.queue.ops.near_end import cutoff


@pytest.mark.parametrize("offset", [-1, 0, 1])
def test_a_fractional_cutoff_allows_a_transition_from_the_exact_frame(
    text: str, offset: int
) -> None:
    frames = 140 * BLOCK + offset
    check_transition(text, "https://a", frames, cutoff(66.4), offset < 0, 40)
