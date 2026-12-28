from dataclasses import replace

import pytest

from ritmelli.audio.effects import PositionRead, ReadPosition
from ritmelli.features.library.state import Download, LibraryState, Record
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.on_deck_asked import deck_asked
from ritmelli.features.queue.on_position_read import position_read
from ritmelli.features.queue.state import DeckAsked, Entry, QueueState
from ritmelli.features.transition.state import DeckChanged
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Outcome, State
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
    channel = "youtube:https://www.youtube.com/@example/live"
    retry = Download(channel, "download", "One", "running", 0.0, None, "r1", False, 0.0)
    old = Record("r1", "One", 200.0, "aaaaaaaaaaa", None, None, "")
    saving = State().put(LibraryState(shelf=(old,), downloads=(retry,)))
    live = Track(channel, "Live", video="bbbbbbbbbbb")
    on_air = saving.put(PlaybackState(live, "playing"))
    replay = DeckAsked(Track("youtube:bbbbbbbbbbb", "Live"), 0.0, False)
    assert deck_asked(on_air, asked).state[QueueState].history == (live,)
    assert deck_asked(on_air, replay).state[QueueState].history == ()
    history = on_air.put(QueueState(history=(zero,)))
    read = PositionRead(ReadPosition(f"track:{channel}"), 37.0)
    assert position_read(history, read).state[LibraryState].shelf == (old,)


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
    replay = DeckAsked(Track(LINK, "New"), 0.0, False)
    again = deck_asked(start, replay).state
    assert again[QueueState] == QueueState()
    assert again[PlaybackState].track == replay.track


def test_a_new_video_takes_the_similar_out_and_the_last_video_or_a_link_not() -> None:
    similar = QueueState(items=(Entry("q1", "mock:two", "Two", similar=True),))
    stopped = replace(similar, played=("youtube:bbbbbbbbbbb", "youtube:aaaaaaaaaaa"))
    video, link = Track("youtube:aaaaaaaaaaa", "One"), Track(LINK, "One")
    starts = ((similar, video), (stopped, video), (similar, link))
    asked = [deck_asked(State().put(q), DeckAsked(t, 0.0, False)) for q, t in starts]
    left = [each.state[QueueState] for each in asked]
    assert left == [QueueState(), stopped, similar]
    playing = State().put(similar).put(PlaybackState(video, "playing"))
    again = deck_asked(playing, DeckAsked(video, 0.0, False))
    assert again.state[QueueState] == similar
