import os
from pathlib import Path

import pytest

from ritmelli.kernel import State
from ritmelli.storage.shelf import run
from ritmelli.storage.shelf.deletions_in_doubt_test import AGAIN
from ritmelli.storage.shelf.deletions_test import closed_too_soon
from ritmelli.storage.shelf.downloaded_again_test import SONG, files, refuse
from ritmelli.storage.shelf.downloads_test import save


def test_a_youtube_song_asked_for_again_keeps_its_file_when_the_app_closes_too_soon(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for end, listed in (("mp4", True), ("webm", False), ("m4a", False)):
        audio = closed_too_soon(tmp_path, f"{SONG.id}.youtube.{end}")
        with monkeypatch.context() as patch:
            if not listed:
                patch.setattr(os, "scandir", refuse)
                run.opened(tmp_path, State())
            save(AGAIN)
        run.opened(tmp_path, State())
        assert files(tmp_path) == {audio.name}
        audio.unlink()
