from dataclasses import replace

import pytest

from ritmelli.features.autoplay.ops.keep_tempo import keep_tempo
from ritmelli.features.autoplay.state import AutoplayState, VideoTempo
from ritmelli.features.library.ops.rows_to_keep_test import FULL
from ritmelli.features.library.state import LibraryState, Record, Tempo
from ritmelli.kernel import Outcome, State
from ritmelli.storage.effects import SaveShelf, SaveTempos

OLD = VideoTempo("youtube:video000001", Tempo(90.0, None))
SAVED = tuple(VideoTempo(ref, OLD.tempo) for ref in FULL)
FAILED = VideoTempo("youtube:failed00001", None)
NOW = VideoTempo(OLD.ref, Tempo(98.0, 100.0))
RECORD = Record("video000001", "One", 200.0, "video000001", None, None, "2000-01-01")
OTHER = replace(RECORD, id="failed00001", youtube_id="failed00001")
OWN = replace(RECORD, tempo=Tempo(90.0, 92.0))
TAKEN = replace(RECORD, tempo=NOW.tempo)


@pytest.mark.parametrize(
    ("record", "after", "shelf_saved"),
    [(RECORD, TAKEN, (SaveShelf((TAKEN, OTHER)),)), (OWN, OWN, ())],
)
def test_a_new_measure_replaces_its_video_row_and_reaches_its_record_with_no_tempo(
    record: Record, after: Record, shelf_saved: tuple[SaveShelf, ...]
) -> None:
    start = State().put(AutoplayState(analyzed=(OLD, FAILED)))
    start = start.put(LibraryState(shelf=(record, OTHER)))
    done = start.put(AutoplayState(analyzed=(FAILED, NOW)))
    done = done.put(LibraryState(shelf=(after, OTHER)))
    assert keep_tempo(start, OLD.ref, NOW.tempo) == Outcome(
        done, effects=(SaveTempos((NOW,)), *shelf_saved)
    )


def test_the_oldest_tempo_past_the_limit_leaves_the_state_and_the_disk() -> None:
    not_leveled = replace(OWN, youtube_id=FULL[0].removeprefix("youtube:"))
    start = State().put(LibraryState(shelf=(not_leveled,)))
    start = start.put(AutoplayState(analyzed=SAVED))
    analyzed = (*SAVED[1:], NOW)
    assert keep_tempo(start, NOW.ref, NOW.tempo) == Outcome(
        start.put(AutoplayState(analyzed=analyzed)), effects=(SaveTempos(analyzed),)
    )
