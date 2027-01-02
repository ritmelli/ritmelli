import os
from pathlib import Path
from typing import Any

import pytest

from ritmelli.features.library.state import DownloadAsked, LibraryState
from ritmelli.kernel import Event, State
from ritmelli.kernel.codec import Json
from ritmelli.storage import disk
from ritmelli.storage.effects import AudioReleased, DeleteAudio, EndUndo
from ritmelli.storage.shelf import run
from ritmelli.storage.shelf.downloaded_again_test import (
    ROW,
    SONG,
    download,
    files,
    refuse,
)
from ritmelli.storage.shelf.downloads_test import save

NAME = f"{SONG.id}.webm"
WAITING = {NAME, f"{NAME}.deleted"}
LINK = DownloadAsked("youtube:https://downloads.example.com/song.mp3", "Song")
SAVED_AT = 10**18


def closed_too_soon(folder: Path, name: str = NAME) -> Path:
    """The app closed while it still held the file of a deleted song."""
    run.opened(folder, State())
    download(folder, name)
    audio = folder / "library" / name
    os.utime(audio, ns=(SAVED_AT, SAVED_AT))
    save()
    assert files(folder) == {name, f"{name}.deleted"}
    return audio


def refuse_write(patch: pytest.MonkeyPatch, name: str) -> None:
    real = disk.rewrite

    def rewrite(path: Path, *given: Any) -> None:
        return refuse() if path.name == name else real(path, *given)

    patch.setattr(disk, "rewrite", rewrite)


def test_the_file_goes_at_the_next_start_also_with_a_download_asked_for_before(
    tmp_path: Path,
) -> None:
    for gone_already in (False, True):
        run.opened(tmp_path, State())
        save(LINK, DownloadAsked(f"youtube:{SONG.id}", "Song"))
        audio = closed_too_soon(tmp_path)
        if gone_already:
            audio.unlink()
        save(DownloadAsked("youtube:fixture0002", "Other"))
        run.opened(tmp_path, State())
        assert files(tmp_path) == set()


def test_a_file_that_is_held_stays_the_app_opens_and_a_later_start_deletes_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    audio = closed_too_soon(tmp_path)
    for call in ("unlink", "stat"):
        real: Any = getattr(Path, call)

        def held(path: Path, real: Any = real, **given: Any) -> Any:
            return refuse() if path == audio else real(path, **given)

        monkeypatch.setattr(Path, call, held)
        assert run.opened(tmp_path, State())[1] == ()
        monkeypatch.undo()
        assert files(tmp_path) == WAITING
    run.opened(tmp_path, State())
    assert files(tmp_path) == set()


def test_a_copy_put_over_the_file_stays_at_the_next_start_and_at_the_release(
    tmp_path: Path,
) -> None:
    for then in ("start", "release", "link and release", "delete"):
        for copy in (True, False):
            audio = closed_too_soon(tmp_path)
            run.delete_audio(DeleteAudio(SONG.id, in_use=True), list[Event]().append)
            if then == "link and release":
                save(LINK)
            if copy:
                os.utime(audio, ns=(SAVED_AT, SAVED_AT))
            if then == "start":
                run.opened(tmp_path, State())
            elif then == "delete":
                run.delete_audio(DeleteAudio(SONG.id, False), list[Event]().append)
            else:
                run.audio_released(AudioReleased(str(audio)), list[Event]().append)
            run.end_undo(EndUndo(SONG.id), list[Event]().append)
            assert files(tmp_path) == ({NAME} if copy else set())


def test_the_file_of_a_song_asked_for_again_stays_also_when_the_disk_refuses_the_save(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for asked in (DownloadAsked(f"youtube:{SONG.id}", "Song"), LINK):
        closed_too_soon(tmp_path)
        refuse_write(monkeypatch, "shelf.json")
        with pytest.raises(PermissionError):
            save(asked)
        monkeypatch.undo()
        run.opened(tmp_path, State())
        assert files(tmp_path) == {NAME}


def test_a_file_that_a_record_cites_and_a_file_of_the_person_stay(
    tmp_path: Path,
) -> None:
    audio = closed_too_soon(tmp_path)
    audio.with_name("song.deleted").write_text("song")
    shelf: Json = {"version": 1, "records": [ROW | {"file": NAME}], "imported": []}
    disk.write(audio.with_name("shelf.json"), shelf)
    run.opened(tmp_path, State())
    assert files(tmp_path) == {NAME, "song.deleted"}


def test_a_delete_that_the_disk_refuses_in_part_loses_neither_the_shelf_nor_the_rest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run.opened(tmp_path, State())
    download(tmp_path, NAME)
    refuse_write(monkeypatch, "shelf.json")
    with pytest.raises(PermissionError):
        save()
    monkeypatch.undo()
    save()
    run.opened(tmp_path, State())
    assert files(tmp_path) == set()

    for refused in ("date", "deleted"):
        download(tmp_path, NAME)
        if refused == "date":
            monkeypatch.setattr(os, "utime", refuse)
        else:
            refuse_write(monkeypatch, f"{NAME}.deleted")
        save()
        monkeypatch.undo()
        state, _ = run.opened(tmp_path, State())
        assert (state[LibraryState].shelf, files(tmp_path)) == ((), {NAME})
