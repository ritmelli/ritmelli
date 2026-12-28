from dataclasses import replace

import pytest

from ritmelli.audio.effects import PositionRead, ReadPosition
from ritmelli.features.library.state import Download, LibraryState, Record
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.on_deck_asked import deck_asked
from ritmelli.features.queue.on_position_read import position_read
from ritmelli.features.queue.on_resolved import resolved
from ritmelli.features.queue.state import DeckAsked, Entry, QueueState
from ritmelli.features.transition.state import DeckChanged
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve, Resolved
from ritmelli.storage.effects import FindAudio

FIND = FindAudio("r1", lane="deck.load")
LINK = "youtube:https://www.youtube.com/live/aaaaaaaaaaa"
MOVED = (DeckChanged(moved=True),)


def test_the_load_takes_the_second_repeat_and_pause_unless_the_app_closes() -> None:
    one = Track("shelf:r1", "One")
    asked = DeckAsked(one, 30.0, True, paused=True)
    paused = PlaybackState(
        one, "paused", repeat=True, anchor=Anchor(0, 30.0), starting=True
    )
    assert deck_asked(State(), asked) == Outcome(
        State().put(paused), effects=(FIND,), events=MOVED
    )
    closing = State().put(WindowState(closing=True))
    assert deck_asked(closing, asked) == Outcome(closing)


def test_the_track_on_the_deck_goes_to_the_history_and_the_start_is_cut() -> None:
    zero, one = Track("mock:zero", "Zero"), Track("shelf:r1", "One", 200.0)
    playing = State().put(PlaybackState(zero, "playing", anchor=Anchor(9, 12.0)))
    deck = PlaybackState(one, "loading", anchor=Anchor(0, 199.95), starting=True)
    after = State().put(QueueState(history=(zero,))).put(deck)
    asked = DeckAsked(one, 500.0, False)
    read = ReadPosition("save:mock:zero")
    assert deck_asked(playing, asked) == Outcome(
        after, effects=(read, FIND), events=MOVED
    )


@pytest.mark.parametrize("ref", ("youtube:aaaaaaaaaaa", "shelf:r1", LINK))
def test_the_song_on_the_deck_asked_again_stays_out_of_the_history(ref: str) -> None:
    record = Record("r1", "One", None, "aaaaaaaaaaa", None, None, "")
    fetched = Download(LINK, "download", "One", "done", 1.0, None, "r1", False, 0.0)
    library = LibraryState(shelf=(record,), downloads=(fetched,))
    start = State().put(library).put(PlaybackState(Track(ref, "One"), "playing"))
    one = Track("shelf:r1", "One")
    deck = PlaybackState(one, "loading", anchor=Anchor(0, 5.0), starting=True)
    asked = deck_asked(start, DeckAsked(one, 5.0, False))
    read = ReadPosition(f"save:{ref}")
    assert asked == Outcome(start.put(deck), effects=(read, FIND), events=MOVED)
    again = deck_asked(start, DeckAsked(Track(LINK, "New"), 0, False)).state
    assert again[QueueState].history == ()
    if ref == one.ref:
        answer = Resolved(Resolve(LINK), "b", "bbbbbbbbbbb")
        assert resolved(again, answer).state[QueueState].history == (one,)
        live = Track(LINK, "Live", video=answer.id)
        air = start.put(PlaybackState(live, "playing"))
        direct = DeckAsked(Track("youtube:bbbbbbbbbbb", "Live"), 0, False)
        assert deck_asked(air, direct).state[QueueState].history == ()
        watch = replace(live, ref="youtube:https://www.youtube.com/watch?v=bbbbbbbbbbb")
        same = deck_asked(air, DeckAsked(watch, 0, False))
        assert same.state[QueueState] == QueueState()
        older = deck_asked(air, DeckAsked(one, 0, False))
        assert older.state[QueueState].history == (live,)
        read = PositionRead(ReadPosition(f"track:{LINK}"), 37)
        back = position_read(air.put(QueueState(history=(one,))), read)
        assert back.state[LibraryState] == library


def test_a_new_video_takes_the_similar_out_and_the_last_video_or_a_link_not() -> None:
    similar = QueueState(items=(Entry("q1", "mock:two", "Two", similar=True),))
    stopped = replace(similar, played=("youtube:bbbbbbbbbbb", "youtube:aaaaaaaaaaa"))
    video, link = Track("youtube:aaaaaaaaaaa", "One"), Track(LINK, "One")
    starts = ((similar, video), (stopped, video), (similar, link))
    asked = [deck_asked(State().put(q), DeckAsked(t, 0.0, False)) for q, t in starts]
    left = [each.state[QueueState] for each in asked]
    assert left == [QueueState(), stopped, similar]
    playing = State().put(similar).put(PlaybackState(video, "playing"))
    assert deck_asked(playing, DeckAsked(video, 0, False)).state[QueueState] == similar
    assert not deck_asked(playing, DeckAsked(link, 0, False)).state[QueueState].waiting
