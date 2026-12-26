from dataclasses import replace

from ritmelli.features.library.ops.stopped_at import stopped_at
from ritmelli.features.library.state import Download, LibraryState, Record
from ritmelli.kernel import State
from ritmelli.storage.effects import SaveShelf

ONE = Record("r1", "One", 200.0, None, None, None, "2000-01-01T00:00:00", 10.0)
TWO = replace(ONE, id="r2", title="Two", youtube_id="abcdefghijk", last_position=30.0)
LINK = "youtube:https://example.com/two"
FIRST = Download("mock:one", "download", "", "done", 1.0, None, "r1", False, 0.0)
SECOND = replace(FIRST, id=LINK, record_id="r2")
LIBRARY = LibraryState(shelf=(ONE, TWO), downloads=(FIRST, SECOND))
SHELF = State().put(LIBRARY)


def test_the_record_keeps_the_second_to_a_tenth_and_the_shelf_is_saved() -> None:
    shelf = (ONE, replace(TWO, last_position=12.5))
    saved = SHELF.put(replace(LIBRARY, shelf=shelf))
    for ref in ("shelf:r2", "youtube:abcdefghijk", LINK):
        assert stopped_at(SHELF, ref, 12.46) == (saved, (SaveShelf(shelf),))


def test_a_record_that_left_the_shelf_saves_nothing() -> None:
    assert stopped_at(SHELF, "shelf:r3", 12.46) == (SHELF, ())
