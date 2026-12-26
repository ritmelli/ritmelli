from dataclasses import replace

import pytest

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.dropped_before import STREAM_DROPPED
from ritmelli.features.queue.state import ChannelWanted
from ritmelli.features.transition.on_resolved import resolved
from ritmelli.features.transition.on_resolved_test import (
    FINDING,
    FOUND,
    PLANNING,
    QUEUE,
    TWO,
    prepared,
)
from ritmelli.kernel import Outcome, State
from ritmelli.ports.analysis.effects import StopAnalysis


@pytest.mark.parametrize(
    ("library", "autoplay"), [("r1", None), (None, "youtube:similar0001")]
)
def test_the_prepare_stops_the_child_of_the_analysis_in_flight(
    library: str | None, autoplay: str | None
) -> None:
    analyzing = LibraryState(shelf=(TWO,), analyzing=library)
    state = State().put(analyzing).put(AutoplayState(analyzing=autoplay))
    state = state.put(QUEUE).put(FINDING)
    assert resolved(state, FOUND) == Outcome(
        state.put(PLANNING),
        effects=(StopAnalysis(), prepared("memory:two", -9.0)),
        events=(ChannelWanted(),),
    )


@pytest.mark.parametrize(
    ("retries", "before"), [(1, 300.0 - STREAM_DROPPED), (2, None)]
)
def test_an_early_end_on_air_is_a_drop_while_a_new_stream_is_left(
    retries: int, before: float | None
) -> None:
    on_air = Track("youtube:aaaaaaaaaaa", "On air", 300.0)
    queue = replace(QUEUE, retrying=on_air.ref, retries=retries)
    playing = State().put(queue).put(PlaybackState(on_air, "playing"))
    [effect] = resolved(playing.put(FINDING), FOUND).effects
    assert effect == replace(prepared("memory:two", None), dropped_before=before)
