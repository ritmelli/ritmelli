from ritmelli.features.library.on_download_failed import download_failed
from ritmelli.features.library.on_downloaded import downloaded
from ritmelli.features.library.ops.played import played
from ritmelli.features.library.save import Save
from ritmelli.features.library.state import DownloadAsked, LibraryState
from ritmelli.features.queue.ops.track_video_test import GOT, LINK, LINKED
from ritmelli.kernel import State
from ritmelli.sources.effects import DownloadAudio, Downloaded, DownloadFailed, Hit
from ritmelli.storage.effects import SaveShelf
from ritmelli.testing import run

OTHER = Hit("youtube:1234567891", "Other", 180.0, None, None)


def retried_link(state: State, /) -> tuple[State, State]:
    retry = run(state, Save(url=LINK))
    saved = SaveShelf(state[LibraryState].shelf, asked=(DownloadAsked(GOT.id, LINK),))
    audio = DownloadAudio(GOT.id, GOT.id)
    assert retry.effects == (saved, audio)
    (job,) = retry.state[LibraryState].downloads
    assert (job.status, job.record_id) == ("running", LINKED.id)
    failed = download_failed(retry.state, DownloadFailed(audio, "offline"))
    moved = downloaded(retry.state, Downloaded(audio, "other.mp3", OTHER, LINKED.added))
    return failed.state, moved.state


def test_the_link_stays_with_its_record_until_another_download_succeeds() -> None:
    shelf = State().put(LibraryState(shelf=(LINKED,), downloads=(GOT,)))
    failed, moved = retried_link(shelf)
    assert failed[LibraryState].downloads[0].status == "error"
    assert played(failed, GOT.id) == LINKED
    other = played(moved, GOT.id)
    assert other is not None and f"youtube:{other.id}" == OTHER.ref
