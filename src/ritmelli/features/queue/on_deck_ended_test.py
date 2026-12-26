from dataclasses import replace

from ritmelli.audio.effects import DeckEnded, LoadDeck, SeekDeck
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.on_deck_ended import deck_ended
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Message, Outcome, State
from ritmelli.sources.effects import Resolve

ENDS = Track("mock:ends", "Ends")
LOAD = LoadDeck("memory:mock:ends", 0.0, False, None, lane="deck.load")
VIDEO = "youtube:aaaaaaaaaaa"
DROPPED = Track(VIDEO, "Dropped", 300.0)
DROPPED_LOAD = LoadDeck(f"memory:{VIDEO}", 0.0, False, None, lane="deck.load")
Q1 = Entry("q1", "mock:one", "One")
MOVED = (DeckChanged(moved=True),)


def test_the_first_entry_loads_the_track_goes_to_history_and_the_error_stays() -> None:
    refused = Message("queue.play_failed", {"title": "Two"}, "Could not play Two.")
    queue = QueueState(items=(Entry("q1", "mock:one", "One"),))
    ends = PlaybackState(ENDS, error=refused, repeat=True)
    start = State().put(queue).put(ends)
    one = Track("mock:one", "One")
    deck = PlaybackState(
        one, "loading", error=refused, anchor=Anchor(0, 0.0), starting=True
    )
    after = State().put(QueueState(history=(ENDS,))).put(deck)
    assert deck_ended(start, DeckEnded(LOAD, 9, 180.0)) == Outcome(
        after, effects=(Resolve("mock:one", lane="deck.load"),), events=MOVED
    )


def test_the_same_load_ends_twice_when_a_seek_plays_it_again() -> None:
    end, again = DeckEnded(LOAD, 9, 180.0), DeckEnded(LOAD, 15, 180.0)
    timed = replace(ENDS, duration=180.0)
    start = State().put(PlaybackState(timed))
    first = PlaybackState(timed, "ended", anchor=Anchor(9, 180.0))
    assert deck_ended(start, end) == Outcome(State().put(first), events=MOVED)
    sought = State().put(replace(first, status="playing"))
    deck = PlaybackState(timed, "ended", anchor=Anchor(15, 180.0))
    assert deck_ended(sought, again) == Outcome(State().put(deck), events=MOVED)


def test_a_youtube_stream_that_drops_loads_again_and_the_queue_waits() -> None:
    said = Message("queue.play_failed", {"title": "Two"}, "Could not play Two.")
    deck = PlaybackState(DROPPED, "playing", said, repeat=True)
    start = State().put(QueueState(items=(Q1,))).put(deck)
    at = Anchor(0, 200.0)
    again = PlaybackState(DROPPED, "loading", said, True, at, starting=True)
    retrying = QueueState(items=(Q1,), retrying=VIDEO, retries=1)
    assert deck_ended(start, DeckEnded(DROPPED_LOAD, 9, 200.0)) == Outcome(
        State().put(retrying).put(again),
        effects=(Resolve(VIDEO, lane="deck.load"),),
        events=MOVED,
    )


def test_the_third_drop_goes_to_the_history_once_and_the_next_one_loads() -> None:
    queue = QueueState(items=(Q1,), retrying=VIDEO, retries=2)
    start = State().put(queue).put(PlaybackState(DROPPED, "playing", repeat=True))
    one = Track("mock:one", "One")
    deck = PlaybackState(one, "loading", anchor=Anchor(0, 0.0), starting=True)
    left = QueueState(history=(DROPPED,), played=(VIDEO,))
    assert deck_ended(start, DeckEnded(DROPPED_LOAD, 9, 200.0)) == Outcome(
        State().put(left).put(deck),
        effects=(Resolve("mock:one", lane="deck.load"),),
        events=MOVED,
    )


def test_with_repeat_on_an_end_near_the_stated_length_starts_the_track_over() -> None:
    deck = PlaybackState(DROPPED, "playing", repeat=True)
    start = State().put(QueueState(items=(Q1,))).put(deck)
    again = start.put(replace(deck, anchor=Anchor(9, 299.95)))
    assert deck_ended(start, DeckEnded(DROPPED_LOAD, 9, 299.95)) == Outcome(
        again, effects=(SeekDeck(0.0),)
    )


def test_with_repeat_on_a_short_track_silent_from_0_goes_on_to_the_queue() -> None:
    short = replace(DROPPED, duration=3.0)
    deck = PlaybackState(short, "playing", repeat=True)
    start = State().put(QueueState(items=(Q1,))).put(deck)
    one = Track("mock:one", "One")
    loading = PlaybackState(one, "loading", anchor=Anchor(0, 0.0), starting=True)
    left = QueueState(history=(short,), played=(VIDEO,))
    assert deck_ended(start, DeckEnded(DROPPED_LOAD, 9, 0.0)) == Outcome(
        State().put(left).put(loading),
        effects=(Resolve("mock:one", lane="deck.load"),),
        events=MOVED,
    )
