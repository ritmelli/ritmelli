from ritmelli.features.library.on_download_failed import download_failed
from ritmelli.features.library.on_downloaded import downloaded
from ritmelli.features.library.ops.played import played
from ritmelli.features.library.save import Save
from ritmelli.features.library.state import LibraryState
from ritmelli.features.queue.ops.track_video_test import GOT, LINK, LINKED
from ritmelli.kernel import State
from ritmelli.sources.effects import DownloadAudio, Downloaded, DownloadFailed, Hit
from ritmelli.testing import run

OTHER = Hit("youtube:1234567891", "Other", 180.0, None, None)


def retried_link(state: State, /) -> tuple[State, State]:
    retry = run(state, Save(url=LINK))
    audio = retry.effects[-1]
    assert isinstance(audio, DownloadAudio)
    failed = download_failed(retry.state, DownloadFailed(audio, "offline"))
    moved = downloaded(retry.state, Downloaded(audio, "other.mp3", OTHER, LINKED.added))
    return failed.state, moved.state


def test_the_link_stays_with_its_record_until_another_download_succeeds() -> None:
    shelf = State().put(LibraryState(shelf=(LINKED,), downloads=(GOT,)))
    failed, moved = retried_link(shelf)
    assert played(failed, GOT.id) == LINKED
    other = played(moved, GOT.id)
    assert other is not None and f"youtube:{other.id}" == OTHER.ref
