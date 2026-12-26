from dataclasses import replace

from ritmelli.audio.effects import AdoptDeck, ArmTransition, DeckHandedOver
from ritmelli.features.autoplay.state import AutoplayState, SimilarAsked
from ritmelli.features.library.state import DeckHeard, LibraryState, Record, Tempo
from ritmelli.features.playback.ops.started import NowPlaying
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_deck_changed_test import PLAN
from ritmelli.features.transition.on_deck_handed_over import deck_handed_over
from ritmelli.features.transition.state import Armed, TransitionState
from ritmelli.kernel import Outcome, State

ONE = Track("mock:one", "One", 240.0)
TWO = Entry("q2", "youtube:bbbbbbbbbbb", "Two")
THREE = Entry("q3", "mock:three", "Three")
SIMILAR = Entry("q4", "youtube:ccccccccccc", "Four", similar=True)
HANDED = DeckHandedOver(ArmTransition("q2"), 9, 0.5, 235.0)
ADOPTED = AdoptDeck(lane="deck.load")
TEMPO = Tempo(127.46, None)


def _armed(entry: Entry) -> TransitionState:
    return TransitionState(
        coming=PLAN, stage="armed", qid="q2", armed=Armed(entry, PLAN)
    )


def _overlap(entry: Entry) -> TransitionState:
    return TransitionState(done=PLAN, stage="overlap", armed=Armed(entry, PLAN))


def test_the_next_track_takes_the_deck_and_the_overlap_keeps_the_plan() -> None:
    queue = QueueState(items=(TWO, SIMILAR))
    state = State().put(PlaybackState(ONE, "playing")).put(queue).put(_armed(TWO))
    two = Track("youtube:bbbbbbbbbbb", "Two", video="bbbbbbbbbbb")
    on_air = PlaybackState(two, "playing", anchor=Anchor(9, 0.5))
    left = State().put(on_air).put(QueueState(history=(ONE,))).put(_overlap(TWO))
    assert deck_handed_over(state, HANDED) == Outcome(
        left.put(AutoplayState(found_of=two.ref, seed_title="Two")),
        effects=(ADOPTED,),
        events=(
            DeckHeard("youtube:bbbbbbbbbbb", 0.5, True),
            SimilarAsked(new_track=True, track=two.ref),
        ),
        result=NowPlaying("youtube:bbbbbbbbbbb", "Two"),
    )


def test_a_new_first_entry_stays_and_the_armed_one_leaves_the_queue() -> None:
    finding = TransitionState(stage="finding", qid="q3", armed=Armed(TWO, PLAN))
    state = State().put(PlaybackState(ONE, "playing")).put(finding)
    for title in ("Two", "Two, renamed since it was armed"):
        queue = QueueState(items=(THREE, replace(TWO, title=title)))
        done = deck_handed_over(state.put(queue), HANDED).state
        assert done[QueueState].items == (THREE,)
        assert done[PlaybackState].track == Track(TWO.ref, title, video="bbbbbbbbbbb")


def test_an_entry_taken_off_the_queue_comes_on_air_from_the_arm() -> None:
    ref = "youtube:ddddddddddd"
    full = Entry("q2", ref, "Two", 200.0, "Channel", "mock:cover", tempo=TEMPO)
    due = TransitionState(stage="due", armed=Armed(full, PLAN))
    state = State().put(PlaybackState(ONE, "playing")).put(due)
    done = deck_handed_over(state, HANDED).state
    two = Track(ref, "Two", 200.0, "Channel", "mock:cover", TEMPO, "ddddddddddd")
    assert done[PlaybackState] == PlaybackState(two, "playing", anchor=Anchor(9, 0.5))
    assert done[TransitionState] == _overlap(full)


def test_a_handover_with_the_deck_loading_another_track_changes_nothing() -> None:
    idle = TransitionState(armed=Armed(TWO, PLAN))
    loading = PlaybackState(Track("mock:three", "Three"), "loading", starting=True)
    state = State().put(loading).put(idle)
    assert deck_handed_over(state, HANDED) == Outcome(state)


def test_a_similar_track_keeps_the_other_similar_tracks_in_the_queue() -> None:
    two = Entry("q2", "youtube:bbbbbbbbbbb", "Two", similar=True)
    state = State().put(PlaybackState(ONE, "playing")).put(_armed(two))
    state = state.put(QueueState(items=(two, SIMILAR)))
    done = deck_handed_over(state, HANDED).state
    assert (done[QueueState].items, done[AutoplayState].last_similar) == (
        (SIMILAR,),
        two.ref,
    )


def test_the_track_going_out_keeps_the_position_it_had_before_the_handover() -> None:
    record = Record("r1", "One", 300.0, None, None, None, "", last_position=42.0)
    one = Track("shelf:r1", "One", 300.0)
    state = State().put(LibraryState(shelf=(record,))).put(_armed(TWO))
    state = state.put(PlaybackState(one, "playing"))
    done = deck_handed_over(state, HANDED)
    assert (done.effects, done.state[LibraryState].shelf) == ((ADOPTED,), (record,))
