from ritmelli.audio.effects import ReadPosition, SilenceQuickSounds, StopDeck
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.skip import Skip, Stopped
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import DeckChanged
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.sources.effects import Resolve
from ritmelli.testing import run

MOVED = (DeckChanged(moved=True),)


def test_the_first_entry_loads_with_repeat_off_and_the_track_goes_to_history() -> None:
    zero = Track("mock:zero", "Zero")
    q1, q2 = Entry("q1", "mock:one", "One"), Entry("q2", "mock:two", "Two")
    deck = PlaybackState(track=zero, status="playing", repeat=True)
    start = State().put(QueueState(items=(q1, q2))).put(deck)
    assert run(start, Skip()) == Outcome(
        State()
        .put(QueueState(items=(q2,), history=(zero,)))
        .put(
            PlaybackState(
                Track("mock:one", "One"),
                "loading",
                anchor=Anchor(0, 0.0),
                starting=True,
            )
        ),
        effects=(ReadPosition("save:mock:zero"),),
        events=MOVED,
        reply_on=Resolve("mock:one", lane="deck.load"),
    )


def test_an_empty_queue_stops_the_deck_and_a_second_or_late_skip_refuses() -> None:
    zero = Track("mock:zero", "Zero")
    stop = run(PlaybackState(zero, "loading", starting=True), Skip())
    assert stop == Outcome(
        State()
        .put(QueueState(history=(zero,)))
        .put(PlaybackState())
        .put(AutoplayState()),
        effects=(StopDeck(lane="deck.load"), SilenceQuickSounds(lane="quick.find")),
        events=MOVED,
        result=Stopped(stopped=True),
    )
    assert run(stop.state, Skip()) == Outcome(
        stop.state, rejected=Rejected("queue.empty")
    )
    playing = State().put(PlaybackState(zero, "playing"))
    assert run(playing, Skip()).effects[0] == ReadPosition("save:mock:zero")
    late = playing.put(WindowState(closing=True))
    assert run(late, Skip()) == Outcome(late, rejected=Rejected("queue.closing"))


def test_a_skip_while_a_dropped_stream_resolves_again_forgets_its_retries() -> None:
    dropped = Track("youtube:aaaaaaaaaaa", "Dropped", 300.0)
    q1 = Entry("q1", "mock:one", "One")
    queue = QueueState(items=(q1,), retrying=dropped.ref, retries=1)
    deck = PlaybackState(dropped, "loading", anchor=Anchor(0, 200.0), starting=True)
    one = Track("mock:one", "One")
    loading = PlaybackState(one, "loading", anchor=Anchor(0, 0.0), starting=True)
    left = QueueState(history=(dropped,), played=(dropped.ref,))
    assert run(State().put(queue).put(deck), Skip()) == Outcome(
        State().put(left).put(loading),
        events=MOVED,
        reply_on=Resolve("mock:one", lane="deck.load"),
    )
