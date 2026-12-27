from dataclasses import replace

from ritmelli.features.library.ops.stopped_at import stopped_at
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.kernel import State
from ritmelli.storage.effects import SaveShelf

ONE = Record("r1", "One", 200.0, None, None, None, "2000-01-01T00:00:00", 10.0)
TWO = replace(ONE, id="r2", title="Two", youtube_id="abcdefghijk", last_position=30.0)
SHELF = State().put(LibraryState(shelf=(ONE, TWO)))


def test_the_record_keeps_the_second_to_a_tenth_and_the_shelf_is_saved() -> None:
    shelf = (ONE, replace(TWO, last_position=12.5))
    saved = State().put(LibraryState(shelf=shelf))
    for ref in ("shelf:r2", "youtube:abcdefghijk"):
        assert stopped_at(SHELF, ref, 12.46) == (saved, (SaveShelf(shelf),))


def test_a_record_that_left_the_shelf_saves_nothing() -> None:
    assert stopped_at(SHELF, "shelf:r3", 12.46) == (SHELF, ())
