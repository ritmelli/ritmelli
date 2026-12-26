from dataclasses import fields, replace

from ritmelli.features.library.state import Tempo
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.ops.take import take
from ritmelli.features.queue.ops.went_back import WentBack, went_back
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve

ONE = Track("mock:one", "One")
HELD = {
    "ref": "mock:two",
    "title": "Two",
    "duration": 200.0,
    "channel": "Channel",
    "thumb": "mock:cover",
    "tempo": Tempo(127.46, None),
    "video": "abcdefghijk",
    "similar": True,
    "seed_title": "One",
    "from_youtube": True,
}


def test_a_record_deleted_on_the_deck_does_not_go_back_to_the_queue() -> None:
    gone = PlaybackState(Track("shelf:r2", "Two"), "playing")
    start = State().put(QueueState(history=(ONE,))).put(gone)
    deck = PlaybackState(ONE, "loading", anchor=Anchor(0, 0.0), starting=True)
    assert went_back(start, False) == Outcome(
        State().put(QueueState()).put(deck),
        effects=(Resolve("mock:one", lane="deck.load"),),
        events=(DeckChanged(moved=True),),
        result=WentBack("previous"),
    )


def test_a_pasted_link_goes_back_to_the_queue_with_the_video_its_stream_gave() -> None:
    link = "youtube:https://www.youtube.com/live/abcdefghijk?si=deck"
    live = PlaybackState(Track(link, "Live", video="abcdefghijk"), "playing")
    start = State().put(QueueState(history=(ONE,))).put(live)
    back = Entry("q0", link, "Live", video="abcdefghijk")
    assert went_back(start, False).state[QueueState].items == (back,)


def test_a_similar_track_goes_back_with_its_similar_mark_and_stays_put() -> None:
    similar = PlaybackState(
        Track("mock:two", "Two", similar=True, seed_title="One"), "playing"
    )
    start = State().put(QueueState(history=(ONE,))).put(similar)
    back = Entry("q0", "mock:two", "Two", similar=True, seed_title="One", pinned=True)
    assert went_back(start, False).state[QueueState].items == (back,)


def test_previous_and_the_deck_keep_each_field_both_track_and_entry_hold() -> None:
    both = {each.name for each in fields(Track)} & {each.name for each in fields(Entry)}
    blanks = Track("", ""), Entry("", "", "")
    leaving = replace(blanks[0], **{name: HELD[name] for name in both})
    deck = PlaybackState(leaving, "playing")
    back = went_back(State().put(QueueState(history=(ONE,))).put(deck), False).state
    entry = back[QueueState].items[0]
    played = take(back, entry.qid)
    kept = {name: getattr(entry, name) for name in both}
    plain = [
        name for name in both for each in blanks if getattr(each, name) == HELD[name]
    ]
    assert (plain, kept, played and played[1]) == ([], HELD, leaving)
