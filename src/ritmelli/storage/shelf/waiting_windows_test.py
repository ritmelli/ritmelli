import sys
from pathlib import Path

import pytest

from ritmelli.kernel import State
from ritmelli.storage.effects import SaveShelf
from ritmelli.storage.shelf import run
from ritmelli.storage.shelf.waiting_test import ONE, events, saved


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows refuses this delete")
def test_a_file_windows_holds_open_goes_at_the_next_start(tmp_path: Path) -> None:
    audio = tmp_path / "library" / f"{ONE}.webm"
    saved(tmp_path, ONE)
    run.save_shelf(SaveShelf((), waiting=(ONE,)), events.append)
    with audio.open("rb"):
        closed = run.delete_waiting()
        _, notes = run.opened(tmp_path, State())
    assert (len(closed), len(notes), audio.exists()) == (1, 1, True)
    run.opened(tmp_path, State())
    assert not audio.exists()
