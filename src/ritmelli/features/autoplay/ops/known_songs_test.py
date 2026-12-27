from dataclasses import replace

from ritmelli.features.autoplay.ops.known_songs import known_songs
from ritmelli.features.autoplay.ops.swap_test import CASED, CLIP, HEAD, SAVED
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.sources.effects import Hit, Similar

BACK = replace(HEAD, kind=None)
STREAM = replace(BACK, ref=CLIP)
ROW = Similar(Hit(CLIP, "Clip", 200.0, None, None), None)


def known(entry: Entry, *found: Similar) -> set[str]:
    queued = SAVED.put(QueueState(items=(entry,)))
    return known_songs(queued.put(AutoplayState(found=found)))


def test_a_song_is_what_the_list_or_a_similar_entry_says_is_one() -> None:
    assert known(HEAD, replace(ROW, kind="song")) == {CLIP}
    assert known(replace(CASED, kind="song")) == {CASED.ref}
    assert known(replace(STREAM, kind="song", similar=False)) == set()


def test_only_a_saved_entry_of_no_known_kind_counts_as_a_song() -> None:
    assert known(BACK) == known(BACK, ROW) == {CLIP}
    assert known(BACK, replace(ROW, kind="video")) == set()
    assert known(BACK, replace(ROW, kind="upload")) == set()
    assert known(HEAD) == known(STREAM) == set()


def test_a_row_with_no_kind_is_a_song_only_when_its_video_is_on_the_shelf() -> None:
    other = Similar(Hit(CASED.ref, "Cased", 200.0, None, None), None)
    assert known(CASED, ROW, other) == {CLIP}
