import os
from itertools import chain, repeat
from pathlib import Path
from typing import Any

import pytest

from ritmelli.kernel import State
from ritmelli.storage.shelf import run
from ritmelli.storage.shelf.deletions_in_doubt_test import AGAIN, hold
from ritmelli.storage.shelf.deletions_test import LINK, WAITING, closed_too_soon
from ritmelli.storage.shelf.downloaded_again_test import SONG, files, refuse
from ritmelli.storage.shelf.downloads_test import save


def refuse_a_look(patch: pytest.MonkeyPatch, call: str, folder: Path) -> None:
    """The system refuses the first of these calls on the folder."""
    real: Any = getattr(os, call)
    refuses = chain([True], repeat(False))

    def look(path: Any, **given: Any) -> Any:
        return refuse() if path == folder and next(refuses) else real(path, **given)

    patch.setattr(os, call, look)


def test_the_app_opens_while_its_folder_cannot_be_looked_at_and_a_later_start_deletes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = closed_too_soon(tmp_path).parent
    with monkeypatch.context() as patch:
        refuse_a_look(patch, "stat", folder)
        assert run.opened(tmp_path, State())[1] == ()
    assert files(tmp_path) == WAITING
    run.opened(tmp_path, State())
    assert files(tmp_path) == set()


def test_the_file_of_a_song_asked_for_again_stays_when_the_folder_cannot_be_listed_then(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for start_refuses, asked, end in (
        ("no start", AGAIN, "mp4"),
        ("open", LINK, "webm"),
        ("scandir", AGAIN, "webm"),
        ("scandir", AGAIN, "m4a"),
    ):
        for call in ("scandir", "stat"):
            audio = closed_too_soon(tmp_path, f"{SONG.id}.{end}")
            with monkeypatch.context() as patch:
                if start_refuses == "open":
                    hold(patch, "open")
                    run.opened(tmp_path, State())
                elif start_refuses == "scandir":
                    refuse_a_look(patch, "scandir", audio.parent)
                    run.opened(tmp_path, State())
            with monkeypatch.context() as patch:
                refuse_a_look(patch, call, audio.parent)
                save(asked)
            run.opened(tmp_path, State())
            assert files(tmp_path) == {audio.name}
            audio.unlink()
