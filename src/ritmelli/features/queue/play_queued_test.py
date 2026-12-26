from ritmelli.audio.effects import ReadPosition
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.play_queued import PlayQueued
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import DeckChanged
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.sources.effects import Resolve
from ritmelli.testing import run

Q1 = Entry("q1", "mock:one", "One")
Q2 = Entry("q2", "mock:two", "Two")
Q3 = Entry("q3", "mock:three", "Three")


def test_the_named_entry_loads_and_the_track_that_left_goes_to_the_history() -> None:
    zero = Track("mock:zero", "Zero")
    deck = PlaybackState(track=zero, status="playing")
    start = State().put(QueueState(items=(Q1, Q2, Q3))).put(deck)
    assert run(start, PlayQueued("q2")) == Outcome(
        State()
        .put(QueueState(items=(Q1, Q3), history=(zero,)))
        .put(
            PlaybackState(
                Track("mock:two", "Two"),
                "loading",
                anchor=Anchor(0, 0.0),
                starting=True,
            )
        ),
        effects=(ReadPosition("save:mock:zero"),),
        events=(DeckChanged(moved=True),),
        reply_on=Resolve("mock:two", lane="deck.load"),
    )


def test_an_entry_that_left_or_any_as_the_app_closes_refuses_and_stays() -> None:
    start = State().put(QueueState(items=(Q1, Q3)))
    assert run(start, PlayQueued("q2")) == Outcome(
        start, rejected=Rejected("queue.gone")
    )
    late = start.put(WindowState(closing=True))
    assert run(late, PlayQueued("q1")) == Outcome(
        late, rejected=Rejected("queue.closing")
    )
