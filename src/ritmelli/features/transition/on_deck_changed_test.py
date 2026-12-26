from dataclasses import replace

from ritmelli.audio.effects import DropTransition, MarkDeck, Plan
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_deck_changed import deck_changed
from ritmelli.features.transition.state import Armed, DeckChanged, TransitionState
from ritmelli.kernel import Outcome, State

PLAN = Plan(False, 0, 0, 0, 1, 0, 0, 0, 6, 6, 0, 1, 6, None, None, None, None)
ONE = Track("mock:one", "One", 200.0)
ONE_AGAIN = Entry("q2", "mock:one", "One")
MOVED = DeckChanged(moved=True)
ARMED = TransitionState(
    coming=PLAN, stage="armed", qid="q2", armed=Armed(ONE_AGAIN, PLAN)
)
EMPTY_QUEUE = State().put(QueueState())


def _mark(seconds: float) -> MarkDeck:
    return MarkDeck(seconds, lane="transition.mark")


def test_a_change_drops_what_was_armed_and_marks_180_s_before_the_end() -> None:
    state = EMPTY_QUEUE.put(PlaybackState(ONE, "playing")).put(ARMED)
    waiting = TransitionState(stage="waiting", armed=ARMED.armed)
    assert deck_changed(state, MOVED) == Outcome(
        state.put(waiting), effects=(DropTransition(), _mark(20.0))
    )


def test_a_track_shorter_than_the_preparation_is_marked_at_its_start() -> None:
    short = Track("mock:short", "Short", 100.0)
    state = EMPTY_QUEUE.put(PlaybackState(short, "playing")).put(TransitionState())
    assert deck_changed(state, MOVED) == Outcome(
        state.put(TransitionState(stage="waiting")), effects=(_mark(0.0),)
    )


def test_a_paused_track_is_marked_and_a_move_clears_the_transition_that_came() -> None:
    state = EMPTY_QUEUE.put(PlaybackState(ONE, "paused"))
    state = state.put(TransitionState(done=PLAN, stage="due"))
    assert deck_changed(state, MOVED) == Outcome(
        state.put(TransitionState(stage="waiting")), effects=(_mark(20.0),)
    )
    changed = state.put(replace(state[TransitionState], burst="changed"))
    assert deck_changed(changed, MOVED) == deck_changed(state, MOVED)


def test_a_track_with_no_duration_is_not_marked() -> None:
    live = Track("mock:live", "Live")
    state = EMPTY_QUEUE.put(PlaybackState(live, "playing"))
    state = state.put(TransitionState(done=PLAN, stage="waiting"))
    assert deck_changed(state, MOVED) == Outcome(state.put(TransitionState()))


def test_repeat_drops_what_was_prepared_and_keeps_the_transition_that_came() -> None:
    state = EMPTY_QUEUE.put(PlaybackState(ONE, "playing", repeat=True))
    state = state.put(TransitionState(done=PLAN, stage="planning", qid="q2"))
    assert deck_changed(state, DeckChanged(moved=False)) == Outcome(
        state.put(TransitionState(done=PLAN)), effects=(DropTransition(),)
    )
    asked = state.put(replace(state[TransitionState], burst="asked"))
    unmoved = DeckChanged(moved=False)
    assert deck_changed(asked, unmoved) == deck_changed(state, unmoved)


def test_a_loading_track_is_not_marked() -> None:
    loading = PlaybackState(ONE, "loading", anchor=Anchor(0, 0.0), starting=True)
    state = EMPTY_QUEUE.put(loading).put(TransitionState())
    assert deck_changed(state, MOVED) == Outcome(state)
