from dataclasses import replace

import pytest

from ritmelli.audio.effects import LoadDeck, PrepareTransition, TransitionFailed
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_resolve_failed_again_test import (
    AFTER,
    AGAIN,
    CHOSEN,
    ON_AIR,
)
from ritmelli.features.transition.on_transition_failed import transition_failed
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome
from ritmelli.ports.clock.effects import Wait

STREAM = "https://a.example/two"
LINK = "youtube:https://soundcloud.com/artist/two"
LINK_AGAIN = replace(AGAIN, lane=f"transition.again:mock:one q20 {LINK}")
OTHER_ID_AGAIN = replace(AGAIN, lane=f"transition.again:mock:one q20 {AFTER.ref}")


@pytest.mark.parametrize(
    ("stream", "reason", "first", "effects"),
    [
        (STREAM, "short_start", CHOSEN, (AGAIN,)),
        (STREAM, "short_start", replace(CHOSEN, ref=LINK), (LINK_AGAIN,)),
        (STREAM, "short_start", replace(CHOSEN, ref=AFTER.ref), (OTHER_ID_AGAIN,)),
        (STREAM, "short_start", replace(CHOSEN, qid=AFTER.qid), ()),
        (STREAM, "no_end", CHOSEN, ()),
        ("two.webm", "short_start", CHOSEN, ()),
    ],
)
def test_only_a_stream_that_gave_too_little_audio_to_plan_with_is_tried_again(
    stream: str, reason: str, first: Entry, effects: tuple[Wait, ...]
) -> None:
    prepared = PrepareTransition(LoadDeck(stream, 0.0, False, None, CHOSEN.ref))
    queued = ON_AIR.put(QueueState(items=(first, AFTER)))
    state = queued.put(TransitionState(stage="planning", qid="q20"))
    assert transition_failed(state, TransitionFailed(prepared, reason)) == Outcome(
        state.put(TransitionState(stage="due")), effects=effects
    )
