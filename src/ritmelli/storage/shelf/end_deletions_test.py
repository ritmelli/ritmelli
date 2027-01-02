from pathlib import Path
from unittest.mock import Mock

import pytest

from ritmelli.kernel import Event, State
from ritmelli.storage.effects import DeleteAudio
from ritmelli.storage.shelf import run
from ritmelli.storage.shelf.deletions_test import (
    NAME,
    WAITING,
    closed_too_soon,
    refuse_write,
)
from ritmelli.storage.shelf.downloaded_again_test import SONG, download, files, plays
from ritmelli.storage.shelf.downloads_test import save


def test_a_file_that_waits_for_the_sound_goes_as_the_app_closes_after_one_try_if_held(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    refused = Mock(side_effect=PermissionError)
    for held in (False, True):
        closed_too_soon(tmp_path)
        run.delete_audio(DeleteAudio(SONG.id, in_use=True), list[Event]().append)
        with monkeypatch.context() as patch:
            if held:
                patch.setattr(Path, "unlink", refused)
            run.end_deletions()
        assert files(tmp_path) == (WAITING if held else set())
    refused.assert_called_once()
    run.opened(tmp_path, State())
    assert files(tmp_path) == set()


def test_the_file_of_a_delete_that_the_disk_did_not_save_stays_for_its_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run.opened(tmp_path, State())
    download(tmp_path, NAME)
    refuse_write(monkeypatch, "shelf.json")
    with pytest.raises(PermissionError):
        save()
    run.end_deletions()
    run.opened(tmp_path, State())
    assert plays() == NAME
