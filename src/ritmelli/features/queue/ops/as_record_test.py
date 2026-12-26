from dataclasses import replace

import pytest

from ritmelli.features.library.state import Download, LibraryState, Record, Tempo
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.as_record import as_record
from ritmelli.features.queue.state import Entry
from ritmelli.kernel import State

VIDEO = "youtube:abcdefghijk"
LINK = "youtube:https://example.com/two"
ONE = Record("r1", "One", 90.0, None, None, None, "2026-01-01T00:00:00")
TWO = Record(
    "R2", "two of Us", 180.0, "abcdefghijk", "mock:Cover", "DJ channel", "2026-01-01"
)
BPM = Tempo(120.0, None)
OFF = Entry("q1", "youtube:aaaaaaaaaaa", "Off")
AGAIN = replace(TWO, id="r3")
MEASURED = replace(TWO, tempo=BPM)
JOB = Download(LINK, "download", LINK, "done", 1.0, None, "R2", False, 0.0)
EARLIER = replace(JOB, id=OFF.ref, record_id="r9")
FILE = Entry("q1", f"{LINK}.mp3", "Two")
LINKED = replace(ONE, id="two~ea8baab0", youtube_id="two~ea8baab0")
JOBS = (EARLIER, JOB, replace(JOB, id=FILE.ref, record_id=LINKED.id))
SHELVED = (ONE, LINKED, MEASURED, AGAIN)
STATE = State().put(LibraryState(shelf=SHELVED, downloads=JOBS))
CASED = Entry("q1", "youtube:ABCDEFGHIJK", "Cased")
LONGER = Entry("q1", f"{LINK}-more", "Longer")
FULL = Entry("q1", VIDEO, "Mine", 181.0, "Other", "mock:other", similar=True)
SHELF = Entry("q1", "shelf:r3", "Again")


def test_a_video_on_the_shelf_goes_as_its_record_and_shows_what_it_showed() -> None:
    assert as_record(STATE, FULL) == replace(FULL, ref="shelf:R2", tempo=BPM)
    known = replace(FULL, tempo=Tempo(90.0, 91.0))
    assert as_record(STATE, known) == replace(known, ref="shelf:R2")


@pytest.mark.parametrize(
    "track",
    [
        Track(LINK, "https://example.com/two"),
        Track(
            "youtube:https://example.com/2",
            "https://example.com/2",
            video="abcdefghijk",
        ),
        Track(VIDEO, "abcdefghijk", video="abcdefghijk"),
    ],
)
def test_a_link_or_a_bare_id_takes_what_it_lacks_from_its_record(track: Track) -> None:
    known = ("shelf:R2", "two of Us", 180.0, "DJ channel", "mock:Cover")
    assert as_record(STATE, track) == Track(*known, BPM, track.video)
    bare = Entry("q1", VIDEO, "abcdefghijk")
    assert as_record(STATE, bare) == Entry("q1", *known, tempo=BPM)


@pytest.mark.parametrize("entry", [OFF, SHELF])
def test_a_record_and_what_is_no_video_of_the_shelf_stay_as_they_are(
    entry: Entry,
) -> None:
    for each in (entry, CASED, LONGER, FILE):
        assert as_record(STATE, each) == each
