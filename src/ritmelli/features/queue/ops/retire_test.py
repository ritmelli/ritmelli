from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.retire import retire
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State

ADDED = "2026-01-01T00:00:00+00:00"
R1 = Record("r1", "One", 180.0, "abcdefghijk", None, None, ADDED)
SHELF = State().put(LibraryState(shelf=(R1,)))
ONE = Track("shelf:r1", "One", 180.0)
VIDEO = "youtube:abcdefghijk"


def test_a_loading_record_counts_as_its_video_and_a_mock_or_a_link_does_not() -> None:
    loading = SHELF.put(PlaybackState(ONE, "loading", starting=True))
    assert retire(loading)[0][QueueState].played == (VIDEO,)
    stream = Track(VIDEO, "One")
    playing = SHELF.put(PlaybackState(stream, "playing"))
    assert retire(playing)[0][QueueState].history == (stream,)
    mock = State().put(PlaybackState(Track("mock:one", "One"), "playing"))
    assert retire(mock)[0][QueueState].played == ()
    pasted = Track("youtube:https://example.com/song", "Song")
    link = State().put(PlaybackState(pasted, "playing"))
    assert retire(link)[0][QueueState].played == ()
    short = State().put(PlaybackState(Track("youtube:abcdefghij", "Ten"), "playing"))
    assert retire(short)[0][QueueState].played == ()


def test_a_pasted_live_link_counts_as_the_video_its_stream_gave() -> None:
    link = "youtube:https://www.youtube.com/live/abcdefghijk?si=deck"
    live = PlaybackState(Track(link, "Live", video="abcdefghijk"), "playing")
    assert retire(State().put(live))[0][QueueState].played == (VIDEO,)


def test_the_same_video_twice_in_a_row_is_played_once() -> None:
    before = QueueState(played=("youtube:zyxwvutsrqp", VIDEO))
    start = SHELF.put(before).put(PlaybackState(ONE, "playing"))
    assert retire(start)[0][QueueState].played == before.played


def test_the_video_past_two_thousand_drops_the_oldest() -> None:
    old = tuple(f"youtube:{n:011d}" for n in range(2000))
    start = SHELF.put(QueueState(played=old)).put(PlaybackState(ONE, "playing"))
    assert retire(start)[0][QueueState].played == (*old[1:], VIDEO)


def test_a_record_that_ended_leaves_with_no_read() -> None:
    assert retire(SHELF.put(PlaybackState(ONE, "ended")))[1] == ()


def test_a_record_deleted_on_the_deck_leaves_no_history_and_no_read() -> None:
    gone = State().put(PlaybackState(ONE, "playing"))
    assert retire(gone) == (gone, ())
