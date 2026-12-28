from dataclasses import replace

import pytest

from ritmelli.features.autoplay.ops.unmeasured import unmeasured
from ritmelli.features.autoplay.state import AlbumTracksAsked, AutoplayState, VideoTempo
from ritmelli.features.library.delete import Delete
from ritmelli.features.library.on_track_analyzed import track_analyzed
from ritmelli.features.library.on_track_analyzed_test import ON_AIR, ONE, TWO
from ritmelli.features.library.state import LibraryState, Tempo
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import NextChanged
from ritmelli.kernel import Outcome
from ritmelli.ports.analysis.effects import AnalyzeTrack, TrackAnalyzed
from ritmelli.sources.effects import FindAlbumTrack, Hit, Similar
from ritmelli.storage.effects import DeleteAudio, FindAudio, SaveShelf, SaveTempos

ROW = VideoTempo("youtube:video000001", Tempo(98.0, 100.0))


def test_the_tempo_of_its_video_goes_to_the_map_once_and_outlives_the_record() -> None:
    seen = replace(ONE, youtube_id="video000001")
    library = LibraryState(shelf=(TWO, seen), analyzing="r1", listen_ref="shelf:r2")
    start = ON_AIR.put(replace(library, listen_left=180.0))
    asked = AnalyzeTrack("r1", "memory:shelf:r1", lane="library.analyze")
    done = track_analyzed(start, TrackAnalyzed(asked, -9.5, 98.0, 100.0))
    shelf = (TWO, replace(seen, lufs=-9.5, tempo=ROW.tempo))
    find = FindAudio("r2", lane="library.analyze")
    saved = (SaveShelf(shelf), find, SaveTempos((ROW,)))
    assert (done.state[AutoplayState].analyzed, done.effects) == ((ROW,), saved)
    left = Delete("r1").apply(done.state).state
    similar = Entry("q1", ROW.ref, "One", 200.0, similar=True)
    assert ROW.ref not in unmeasured(left.put(QueueState(items=(similar,))))


def test_a_record_that_left_keeps_its_video_tempo_for_the_queue_and_the_deck() -> None:
    record, track = "video000001", Track(ROW.ref, "One", 200.0)
    entry = Entry("q1", ROW.ref, "One", 200.0)
    left = LibraryState(analyzing=record)
    start = ON_AIR.put(left).put(PlaybackState(track, "playing"))
    start = start.put(QueueState(items=(entry,)))
    asked = AnalyzeTrack(record, f"memory:shelf:{record}", lane="library.analyze")
    done = start.put(replace(left, analyzed=(record,), analyzing=None))
    done = done.put(PlaybackState(replace(track, tempo=ROW.tempo), "playing"))
    done = done.put(QueueState(items=(replace(entry, tempo=ROW.tempo),)))
    gone = (DeleteAudio(record, in_use=False), SaveTempos((ROW,)))
    assert track_analyzed(start, TrackAnalyzed(asked, None, 98.0, 100.0)) == Outcome(
        done.put(AutoplayState(analyzed=(ROW,))), effects=gone
    )


@pytest.mark.parametrize("record", ["video000001", "r2"])
def test_a_record_deleted_on_the_deck_keeps_its_late_tempo_and_is_not_measured_again(
    record: str,
) -> None:
    track = Track(f"shelf:{record}", "Two")
    fast = Entry("q1", "youtube:fast0000001", "Fast", 200.0, similar=True)
    near = Entry("q2", "youtube:near0000001", "Near", 200.0, similar=True)
    tempos = (VideoTempo(near.ref, Tempo(121.0, 121.0)),)
    left = LibraryState(analyzing=record)
    start = ON_AIR.put(left).put(PlaybackState(track, "playing"))
    start = start.put(QueueState(items=(fast, near)))
    start = start.put(AutoplayState(analyzed=tempos))
    asked = AnalyzeTrack(record, f"memory:shelf:{record}", lane="library.analyze")
    late = track_analyzed(start, TrackAnalyzed(asked, None, 118.0, 120.0))
    kept = (*tempos, VideoTempo(f"youtube:{record}", Tempo(118.0, 120.0)))
    done = start.put(replace(left, analyzed=(record,), analyzing=None))
    done = done.put(PlaybackState(replace(track, tempo=kept[1].tempo), "playing"))
    done = done.put(QueueState(items=(replace(near, tempo=tempos[0].tempo), fast)))
    assert late == Outcome(
        done.put(AutoplayState(analyzed=kept)),
        effects=(DeleteAudio(record, in_use=True), SaveTempos(kept)),
        events=(NextChanged(),),
    )
    assert unmeasured(late.state) == {fast.ref: 200.0}


def test_a_measure_on_the_shelf_or_off_it_asks_the_album_of_a_clip_it_brings() -> None:
    clip = Similar(Hit("youtube:clip0000001", "Clip", 200.0, None, None), "video")
    listed = ON_AIR.put(AutoplayState(found=(clip,)))
    for record in ("r1", "video000001"):
        start = listed.put(LibraryState(shelf=(ONE, TWO), analyzing=record))
        asked = AnalyzeTrack(record, f"memory:shelf:{record}", lane="library.analyze")
        done = track_analyzed(start, TrackAnalyzed(asked, None, 98.0, 100.0))
        assert done.events[-1] == AlbumTracksAsked((FindAlbumTrack(clip.hit, "video"),))
