from dataclasses import replace

import pytest

from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.transition.on_resolved import resolved
from ritmelli.features.transition.on_resolved_test import (
    FINDING,
    FOUND,
    QUEUE,
    prepared,
)
from ritmelli.kernel import State


@pytest.mark.parametrize(("retries", "before"), [(1, 295.0), (2, None)])
def test_an_end_over_5_s_early_on_air_is_a_drop_while_a_new_stream_is_left(
    retries: int, before: float | None
) -> None:
    on_air = Track("youtube:aaaaaaaaaaa", "On air", 300.0)
    queue = replace(QUEUE, retrying=on_air.ref, retries=retries)
    playing = State().put(queue).put(PlaybackState(on_air, "playing"))
    [effect] = resolved(playing.put(FINDING), FOUND).effects
    assert effect == replace(prepared("memory:two", None), dropped_before=before)
