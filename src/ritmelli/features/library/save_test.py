from ritmelli.features.library.save import Save
from ritmelli.features.library.state import Download, LibraryState, Record
from ritmelli.features.library.state import DownloadAsked as Asked
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.sources.effects import DownloadAudio, SearchTracks
from ritmelli.storage.effects import SaveShelf
from ritmelli.testing import run, sent

ONE = Record("r1", "One", 200.0, "aaaaaaaaaaa", None, None, "2000-01-01T00:00:00")
START = State().put(LibraryState(shelf=(ONE,)))
TWO = "youtube:bbbbbbbbbbb"
LINK = "https://example.com/two"


def _downloading(ref: str, label: str, /) -> State:
    download = Download(ref, "download", label, "running", 0.0, None, None, False, 0.0)
    return START.put(LibraryState(shelf=(ONE,), downloads=(download,)))


def _saved(ref: str, label: str, /) -> SaveShelf:
    return SaveShelf((ONE,), asked=(Asked(ref, label),))


def test_an_id_or_a_link_downloads_once_and_a_video_on_the_shelf_does_not() -> None:
    saving = _downloading(TWO, "Two")
    assert run(START, Save(youtube_id=" bbbbbbbbbbb ", title="Two")) == Outcome(
        saving, effects=(_saved(TWO, "Two"), DownloadAudio(TWO, TWO))
    )
    assert run(saving, Save(url="https://youtu.be/bbbbbbbbbbb")) == Outcome(
        saving, effects=(_saved(TWO, "Two"),)
    )
    watch = "https://www.youtube.com/watch?v=aaaaaaaaaaa"
    assert run(START, Save(url=watch)) == Outcome(START)


def test_another_link_downloads_as_itself_and_any_other_text_searches_first() -> None:
    ref = f"youtube:{LINK}"
    assert run(START, Save(url=LINK)) == Outcome(
        _downloading(ref, LINK), effects=(_saved(ref, LINK), DownloadAudio(ref, ref))
    )
    http = run(START, Save(url="http://example.com/three")).state[LibraryState]
    assert http.downloads[0].id == "youtube:http://example.com/three"
    example = sent(Save)
    searched = SearchTracks("one", 1, 0, tag="save")
    assert run(START, example) == Outcome(START, reply_on=searched)


def test_nothing_to_save_or_a_shelf_file_that_did_not_open_refuses() -> None:
    blocked = START.put(LibraryState(shelf=(ONE,), unread=("library/shelf.json",)))
    assert run(START, Save()) == Outcome(START, rejected=Rejected("search.empty"))
    assert run(blocked, Save(youtube_id="bbbbbbbbbbb")) == Outcome(
        blocked, rejected=Rejected("library.read_only")
    )
