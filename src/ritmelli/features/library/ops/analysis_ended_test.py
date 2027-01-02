import pytest

from ritmelli.features.library.on_analysis_failed_test import ONE
from ritmelli.features.library.ops.analysis_ended import analysis_ended
from ritmelli.features.library.state import Download, LibraryState
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.kernel import State
from ritmelli.storage.effects import DeleteAudio


@pytest.mark.parametrize(
    ("brought", "gone"),
    [("r1", (DeleteAudio("r1", in_use=True),)), ("r2", ())],
)
def test_a_record_back_during_its_analysis_lets_the_file_from_before_go(
    brought: str, gone: tuple[DeleteAudio, ...]
) -> None:
    done = Download(
        "youtube:one", "download", "One", "done", 1.0, None, brought, False, 0.0
    )
    library = LibraryState(shelf=(ONE,), downloads=(done,), analyzing="r1")
    start = State().put(library).put(PlaybackState(Track("shelf:r1", "One"), "playing"))
    assert analysis_ended(start, "r1").effects == gone
