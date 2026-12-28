from dataclasses import replace

from ritmelli.features.library.on_download_asked import download_asked
from ritmelli.features.library.on_downloaded import downloaded
from ritmelli.features.library.on_tracks_found import tracks_found
from ritmelli.features.library.save import Save
from ritmelli.features.library.state import Download, LibraryState, Record
from ritmelli.features.library.state import DownloadAsked as Asked
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.sources import effects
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


def test_an_id_or_a_link_downloads_once_and_a_video_on_the_shelf_does_not() -> None:
    saving = _downloading(TWO, "Two")
    saved = SaveShelf((ONE,), asked=(Asked(TWO, "Two"),))
    assert run(START, Save(youtube_id=" bbbbbbbbbbb ", title="Two")) == Outcome(
        saving, effects=(saved, DownloadAudio(TWO, TWO))
    )
    assert run(saving, Save(url="https://youtu.be/bbbbbbbbbbb")) == Outcome(
        saving, effects=(saved,)
    )
    search = run(START, Save(query="Two")).reply_on
    assert isinstance(search, SearchTracks)
    link = "https://www.youtube.com/live/bbbbbbbbbbb?si=MixedCase"
    pasted = Save(url=link.replace("https", "HTTPS"))
    started = run(START, pasted)
    audio = DownloadAudio(f"youtube:{link}", f"youtube:{link}")
    assert started.effects[-1] == audio
    library = started.state[LibraryState]
    (original,) = library.downloads
    active = replace(original, progress=0.3, play=True)
    live = started.state.put(replace(library, downloads=(active,)))
    same = SaveShelf((ONE,), asked=(Asked(f"youtube:{link}", link),))
    reused = run(live, Save(url=link))
    hit = effects.Hit(TWO, "Two", 180.0, "Channel", None)
    assert reused == Outcome(live, effects=(same,))
    assert run(live, Save(youtube_id="bbbbbbbbbbb")) == reused
    assert tracks_found(live, effects.TracksFound(search, (hit,))) == reused
    assert download_asked(live, Asked(TWO, "Two")) == reused
    short = Asked("youtube:https://youtu.be/bbbbbbbbbbb", "Two")
    assert download_asked(live, short) == reused
    assert run(saving, pasted) == Outcome(saving, effects=(saved,))
    done = downloaded(live, effects.Downloaded(audio, "two.webm", hit, ONE.added)).state
    assert run(done, Save(url=link)) == Outcome(done)
    jobs = (replace(active, status="error"), replace(active, id="youtube:ccccccccccc"))
    others = START.put(replace(START[LibraryState], downloads=jobs))
    new = run(others, Save(youtube_id="bbbbbbbbbbb"))
    assert new.effects[-1] == DownloadAudio(TWO, TWO)
    assert run(others, Save(url=LINK)).effects[-1] == DownloadAudio(
        f"youtube:{LINK}", f"youtube:{LINK}"
    )
    watch = "https://www.youtube.com/watch?v=aaaaaaaaaaa"
    assert run(START, Save(url=watch)) == Outcome(START)


def test_another_link_downloads_as_itself_and_any_other_text_searches_first() -> None:
    ref = f"youtube:{LINK}"
    saved = SaveShelf((ONE,), asked=(Asked(ref, LINK),))
    assert run(START, Save(url=LINK)) == Outcome(
        _downloading(ref, LINK), effects=(saved, DownloadAudio(ref, ref))
    )
    third = Save(url="http://example.com/three")
    http = run(_downloading(ref, LINK), third).state[LibraryState]
    assert [job.id for job in http.downloads] == [ref, f"youtube:{third.url}"]
    example = sent(Save)
    searched = SearchTracks("one", 1, 0, tag="save")
    assert run(START, example) == Outcome(START, reply_on=searched)


def test_nothing_to_save_or_a_shelf_file_that_did_not_open_refuses() -> None:
    blocked = START.put(LibraryState(shelf=(ONE,), unread=("library/shelf.json",)))
    assert run(START, Save()) == Outcome(START, rejected=Rejected("search.empty"))
    assert run(blocked, Save(youtube_id="bbbbbbbbbbb")) == Outcome(
        blocked, rejected=Rejected("library.read_only")
    )
