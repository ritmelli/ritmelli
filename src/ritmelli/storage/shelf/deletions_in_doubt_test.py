import os
from itertools import chain, repeat
from pathlib import Path
from typing import Any

import pytest

from ritmelli.features.library.state import DownloadAsked
from ritmelli.kernel import Event, State
from ritmelli.storage.effects import DeleteAudio
from ritmelli.storage.shelf import run
from ritmelli.storage.shelf.deletions_test import (
    LINK,
    NAME,
    SAVED_AT,
    WAITING,
    closed_too_soon,
)
from ritmelli.storage.shelf.downloaded_again_test import SONG, download, files, refuse
from ritmelli.storage.shelf.downloads_test import held, opened, rows, save

AGAIN = DownloadAsked(f"youtube:{SONG.id}", "Song")


def hold(patch: pytest.MonkeyPatch, *calls: str, after: int = 0) -> None:
    """Another program holds <name>.deleted, after some of the calls worked."""
    refuses = chain(repeat(False, after), repeat(True))
    for call in calls:
        real: Any = getattr(Path, call)

        def tried(path: Path, *given: Any, real: Any = real, **named: Any) -> Any:
            if path.suffix == ".deleted" and next(refuses):
                refuse()
            return real(path, *given, **named)

        patch.setattr(Path, call, tried)


def stop_the_clock(patch: pytest.MonkeyPatch) -> None:
    real = os.utime

    def date(path: Path, times: Any = (2e9, 2e9), **given: Any) -> None:
        return real(path, **given) if given else real(path, times)

    patch.setattr(os, "utime", date)


def test_a_file_whose_date_cannot_be_read_stays_and_a_later_start_deletes_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for copy in (True, False):
        audio = closed_too_soon(tmp_path)
        if copy:
            os.utime(audio, ns=(SAVED_AT, SAVED_AT))
        hold(monkeypatch, "open", after=1 if copy else 0)
        assert run.opened(tmp_path, State())[1] == ()
        monkeypatch.undo()
        assert files(tmp_path) == WAITING
        run.opened(tmp_path, State())
        assert files(tmp_path) == ({NAME} if copy else set())


def test_the_file_of_a_song_asked_for_again_stays_while_its_deletion_cannot_be_taken_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stop_the_clock(monkeypatch)
    for asked in (AGAIN, LINK):
        for calls in (["unlink"], ["unlink", "open"]):
            closed_too_soon(tmp_path)
            with monkeypatch.context() as patch:
                hold(patch, *calls)
                save(asked)
                while opened(tmp_path):
                    run.count_start(())
            save()
            run.opened(tmp_path, State())
            assert files(tmp_path) == {NAME}


def test_a_delete_after_the_new_request_cleans_up_again_whatever_the_disk_refused_then(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for refuses_the_date in (False, True):
        closed_too_soon(tmp_path)
        with monkeypatch.context() as patch:
            hold(patch, "unlink")
            if refuses_the_date:
                patch.setattr(os, "utime", refuse)
            save(AGAIN)
        assert held(tmp_path) == rows(0, AGAIN)
        download(tmp_path, NAME)
        save()
        assert files(tmp_path) == WAITING
        run.opened(tmp_path, State())
        assert files(tmp_path) == set()


def test_a_file_of_the_person_that_ends_in_deleted_is_neither_written_nor_deleted(
    tmp_path: Path,
) -> None:
    theirs = tmp_path / "library" / f"{NAME}.deleted"
    run.opened(tmp_path, State())
    nearly = ('{"deleted": true}', '{"deleted": 7, "title": "kept"}')
    for content in ("audio", "7", *nearly):
        for set_aside in (False, True):
            download(tmp_path, NAME)
            theirs.write_text(content)
            if set_aside:
                theirs.with_suffix("").unlink()
            save()
            run.delete_audio(DeleteAudio(SONG.id, not set_aside), list[Event]().append)
            run.opened(tmp_path, State())
            assert files(tmp_path) == ({theirs.name} if set_aside else WAITING)
            assert theirs.read_text("utf-8") == content
