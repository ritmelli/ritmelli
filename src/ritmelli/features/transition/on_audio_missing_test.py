from ritmelli.features.transition.on_audio_missing import audio_missing
from ritmelli.features.transition.on_next_changed_test import FINDING, NOW_FIRST
from ritmelli.features.transition.on_resolve_failed_test import MISSING
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome


def test_a_file_gone_during_a_burst_leaves_the_first_entry_of_now_to_be_asked() -> None:
    changed = TransitionState(stage="finding", qid="q3", burst="changed")
    state = NOW_FIRST.put(changed)
    assert audio_missing(state, MISSING) == Outcome(state)
    assert audio_missing(NOW_FIRST.put(FINDING), MISSING) == Outcome(
        NOW_FIRST.put(TransitionState(burst="asked"))
    )
