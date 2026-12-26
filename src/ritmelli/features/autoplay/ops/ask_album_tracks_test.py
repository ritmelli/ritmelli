from ritmelli.features.autoplay.ops.ask_album_tracks import (
    next_album_lookups,
    wanted_lookups,
)
from ritmelli.features.autoplay.ops.swap_test import CASED, CLIP, SAVED
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import FindAlbumTrack, Hit, Similar


def clip(n: int, /) -> Similar:
    return Similar(Hit(f"youtube:clip00000{n:02d}", f"C{n}", 200, None, None), "video")


def test_at_most_five_lookups_go_out_and_refs_already_out_are_skipped() -> None:
    assert next_album_lookups(State()) == Outcome(State())
    clips = tuple(map(clip, range(7)))
    five = tuple(FindAlbumTrack(each.hit, "video") for each in clips[:5])
    refs = tuple(each.hit.ref for each in clips[:5])
    after = State().put(AutoplayState(found=clips, looking_up=refs))
    first = next_album_lookups(State().put(AutoplayState(found=clips)))
    assert first == Outcome(after, five) and next_album_lookups(after) == Outcome(after)
    three = State().put(AutoplayState(found=clips, looking_up=refs[:3]))
    assert next_album_lookups(three) == Outcome(after, effects=five[3:])


def test_a_repeated_ref_in_the_radio_is_asked_once() -> None:
    a, b = clip(0), clip(1)
    found = (a, Similar(Hit(a.hit.ref, "A", 200.0, None, None), "video"), b)
    asked = (FindAlbumTrack(a.hit, "video"), FindAlbumTrack(b.hit, "video"))
    end = AutoplayState(found=found, looking_up=(a.hit.ref, b.hit.ref))
    got = next_album_lookups(State().put(AutoplayState(found=found)))
    assert got == Outcome(State().put(end), asked)


def test_the_album_track_of_a_saved_clip_is_asked() -> None:
    refs = (CASED.ref, CLIP)
    cased, saved = (Similar(Hit(r, r, 200.0, None, None), "video") for r in refs)
    autoplay = AutoplayState(found=(cased, saved), refused=(CASED.ref,))
    asked = next_album_lookups(SAVED.put(autoplay))
    assert asked.effects == (FindAlbumTrack(saved.hit, "video"),)


def test_the_album_track_of_a_song_is_asked_neither_at_first_nor_again() -> None:
    song = Similar(Hit(CLIP, "Clip", 200.0, None, None), "song")
    listed = SAVED.put(AutoplayState(found=(song,)))
    assert next_album_lookups(listed) == Outcome(listed)
    assert CLIP not in wanted_lookups(listed)
