from dataclasses import replace

import pytest

from ritmelli.features.library.on_download_asked import download_asked
from ritmelli.features.library.state import Download, DownloadAsked, LibraryState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import DownloadAudio
from ritmelli.storage.effects import SaveShelf

TWO = "youtube:bbbbbbbbbbb"


@pytest.mark.parametrize("play", (True, False))
def test_a_failed_download_goes_again_beside_the_others_and_then_waits(
    play: bool,
) -> None:
    again = Download(TWO, "download", "Two", "running", 0.0, None, None, play, 0.0)
    three = replace(again, id="youtube:ccccccccccc", play=True)
    start = State().put(LibraryState(downloads=(replace(again, status="error"), three)))
    after = State().put(LibraryState(downloads=(three, again)))
    asked = DownloadAsked(TWO, "Two")
    saved, sent = SaveShelf((), asked=(asked,)), DownloadAudio(TWO, TWO)
    assert download_asked(start, asked) == Outcome(after, effects=(saved, sent))
    other = DownloadAsked(TWO, "Another name")
    assert download_asked(after, other) == Outcome(after, effects=(saved,))
