import pytest

from ritmelli.audio.effects import LoadDeck, PrepareTransition, TransitionFailed
from ritmelli.features.transition.on_resolve_failed_again_test import AGAIN
from ritmelli.features.transition.on_transition_failed import transition_failed
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.clock.effects import Wait

STREAM = "https://a.example/two"


@pytest.mark.parametrize(
    ("stream", "reason", "effects"),
    [
        (STREAM, "short_start", (AGAIN,)),
        (STREAM, "no_end", ()),
        (STREAM, "short_end", ()),
        ("two.webm", "short_start", ()),
    ],
)
def test_only_a_stream_that_gave_too_little_audio_to_plan_with_is_tried_again(
    stream: str, reason: str, effects: tuple[Wait, ...]
) -> None:
    prepared = PrepareTransition(LoadDeck(stream, 0.0, False, None))
    state = State().put(TransitionState(stage="planning", qid="q20"))
    assert transition_failed(state, TransitionFailed(prepared, reason)) == Outcome(
        State().put(TransitionState(stage="due")), effects=effects
    )
