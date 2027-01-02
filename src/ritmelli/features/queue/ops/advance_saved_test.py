from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.state import Download, LibraryState, Record
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.ops.advance import advance
from ritmelli.features.queue.ops.advance_test import ZERO
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State
from ritmelli.storage.effects import FindAudio


def test_a_song_saved_since_it_was_queued_plays_the_file_of_its_record() -> None:
    video = "youtube:aaaaaaaaaaa"
    record = Record("r1", "One", 180.0, "aaaaaaaaaaa", None, "Channel", "2026-01-01")
    queue = QueueState(items=(Entry("q1", video, "One", 180.0, job=video),))
    state = State().put(LibraryState(shelf=(record,))).put(queue)
    one = Track("shelf:r1", "One", 180.0, "Channel", video="aaaaaaaaaaa")
    deck = PlaybackState(one, "loading", anchor=Anchor(0, 0.0), starting=True)
    after = state.put(QueueState()).put(deck)
    followed = after.put(AutoplayState(found_of=video, seed_title="One"))
    assert advance(state, None) == (followed, (), FindAudio("r1", lane="deck.load"))


def test_a_downloaded_live_takes_the_similar_out_as_its_record_does() -> None:
    link = "youtube:https://www.youtube.com/live/ccccccccccc"
    record = Record("r1", "Live", 180.0, "ccccccccccc", None, None, "2026-01-01")
    job = Download(link, "download", "Live", "done", 1.0, None, "r1", False, 0.0)
    two = Entry("q2", "youtube:bbbbbbbbbbb", "Two", similar=True)
    queue = QueueState(items=(Entry("q1", link, "Live", job=link), two))
    state = State().put(LibraryState(shelf=(record,), downloads=(job,))).put(queue)
    state = state.put(AutoplayState(found_of="youtube:base0000001"))
    taken = advance(state.put(PlaybackState(ZERO, "ended")), None)
    assert taken is not None and taken[0][QueueState].items == ()
    assert taken[0][AutoplayState].found_of == "youtube:ccccccccccc"
