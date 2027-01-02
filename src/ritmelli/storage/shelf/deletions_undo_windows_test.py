import sys
from pathlib import Path

import pytest

from ritmelli.kernel import State
from ritmelli.storage.shelf import run
from ritmelli.storage.shelf.deletions_test import WAITING
from ritmelli.storage.shelf.deletions_undo_test import back, delete_audio, held, waits
from ritmelli.storage.shelf.downloaded_again_test import files, plays


@pytest.mark.skipif(sys.platform != "win32", reason="the rename Windows refuses")
def test_an_open_file_keeps_its_name_and_a_closed_one_waits(tmp_path: Path) -> None:
    audio = held(tmp_path)
    with audio.open("rb"), pytest.raises(PermissionError):
        delete_audio()
    assert audio.read_text("utf-8") == "old"
    run.opened(tmp_path, State())
    assert files(tmp_path) == set()

    assert waits(tmp_path).read_text("utf-8") == "old"
    back()
    assert (plays(), files(tmp_path)) == ("old", WAITING)
