import pytest

from ritmelli.features.library.ops.analysis_ended import analysis_ended
from ritmelli.features.library.state import Download, LibraryState, Record
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.kernel import State
from ritmelli.storage.effects import DeleteAudio


@pytest.mark.parametrize(
    ("brought", "deck", "gone"),
    [
        ("r1", "shelf:r2", (DeleteAudio("r1", in_use=False),)),
        ("r1", "shelf:r1", (DeleteAudio("r1", in_use=True),)),
        ("r2", "shelf:r1", ()),
    ],
)
def test_a_record_back_during_its_analysis_lets_the_file_from_before_go(
    brought: str, deck: str, gone: tuple[DeleteAudio, ...]
) -> None:
    one = Record("r1", "One", 200.0, None, None, None, "2000-01-01T00:00:00")
    done = Download(
        "youtube:one", "download", "One", "done", 1.0, None, brought, False, 0.0
    )
    library = LibraryState(shelf=(one,), downloads=(done,), analyzing="r1")
    start = State().put(library).put(PlaybackState(Track(deck, "One"), "playing"))
    assert analysis_ended(start, "r1").effects == gone
