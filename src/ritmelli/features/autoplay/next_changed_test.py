from ritmelli.features.autoplay.on_album_track_found import swap_for_album_track
from ritmelli.features.autoplay.on_similar_found import similar_found
from ritmelli.features.autoplay.on_similar_found_test import ASKED, entry, similar
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import QueueState, SimilarOrderedAfterEnd
from ritmelli.features.transition.state import NextChanged
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import (
    AlbumTrack,
    AlbumTrackFound,
    FindAlbumTrack,
    Hit,
    Similar,
    SimilarFound,
)


def test_a_similar_entry_that_fills_an_empty_queue_is_the_new_first() -> None:
    start = State().put(QueueState(next_qid=5)).put(AutoplayState())
    found = SimilarFound(ASKED, (similar("fits0000001"),))
    filled = QueueState(items=(entry("q5", "fits0000001"),), next_qid=6)
    assert similar_found(start, found) == Outcome(
        start.put(filled).put(AutoplayState(found=found.tracks, found_of=ASKED.ref)),
        events=(NextChanged(),),
    )


def test_an_album_track_that_fills_the_queue_of_an_ended_deck_tells_the_queue() -> None:
    deck = PlaybackState(Track("youtube:seed0000000", "Artist - Song"), "ended")
    hit = Hit("youtube:clip0000001", "Artist - Song (Live)", 200.0, "Channel", None)
    start = State().put(deck).put(AutoplayState(found=(Similar(hit, "video"),)))
    other_song = AlbumTrack("youtube:album000001", "Tune", "Artist", None, 238.0)
    answer = AlbumTrackFound(FindAlbumTrack(hit, "video"), other_song)
    done = swap_for_album_track(start, answer)
    assert [each.ref for each in done.state[QueueState].items] == [other_song.ref]
    assert done.events == (NextChanged(), SimilarOrderedAfterEnd())
