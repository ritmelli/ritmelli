from dataclasses import replace

import pytest

from ritmelli.features.library.on_download_failed_test import START, THREE, TWO
from ritmelli.features.library.on_download_skipped import NO_FILE, download_skipped
from ritmelli.features.library.ops.download import download
from ritmelli.features.library.state import Download, DownloadAsked, LibraryState
from ritmelli.features.queue.state import DownloadLost
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import DownloadAudio, DownloadSkipped
from ritmelli.storage.effects import SaveShelf

SENT = DownloadAudio(TWO, TWO)
LOST = DownloadLost(TWO, NO_FILE)
SAVED = SaveShelf((), asked=(DownloadAsked(TWO, "Two", save=True),))
RECORDING = Download(TWO, "endless", "Two", "running", 0.0, None, None, False, 0.0)


def test_a_live_stream_that_only_plays_ends_with_no_record_and_no_error() -> None:
    [two, three] = START[LibraryState].downloads
    ended = LibraryState(downloads=(replace(two, status="done"), three))
    assert download_skipped(START, DownloadSkipped(SENT)) == Outcome(
        State().put(ended), effects=(SaveShelf((), ended=(TWO,)),), events=(LOST,)
    )


@pytest.mark.parametrize("saves", ((False, True), (True, False)))
def test_a_live_stream_that_a_person_asked_to_save_records_also_when_it_plays(
    saves: tuple[bool, ...],
) -> None:
    state = State().put(LibraryState(downloads=(THREE,)))
    for save in saves:
        state, _ = download(state, TWO, "Two", save)
    after = State().put(LibraryState(downloads=(THREE, RECORDING)))
    assert download_skipped(state, DownloadSkipped(SENT)) == Outcome(
        after, effects=(replace(SENT, endless=True),), events=(LOST,)
    )
    for save in saves:
        assert download(after, TWO, "Again", save) == (after, (SAVED,))


@pytest.mark.parametrize("ended", (False, True))
def test_a_play_keeps_the_ask_of_a_save_that_failed_and_not_of_one_that_ended(
    ended: bool,
) -> None:
    job = replace(RECORDING, status="done" if ended else "error")
    state = State().put(LibraryState(downloads=(job,)))
    asked = SaveShelf((), asked=(DownloadAsked(TWO, "Again", save=not ended),))
    kind = "download" if ended else "save"
    again = replace(RECORDING, kind=kind, label="Again")
    after = State().put(LibraryState(downloads=(again,)))
    assert download(state, TWO, "Again") == (after, (asked, SENT))
