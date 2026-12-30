import os
from pathlib import Path
from typing import Any

import pytest

from ritmelli.features.library.state import DownloadAsked, LibraryState
from ritmelli.kernel import Event, State
from ritmelli.kernel.codec import Json
from ritmelli.storage import disk
from ritmelli.storage.effects import DeleteAudio
from ritmelli.storage.shelf import run
from ritmelli.storage.shelf.downloaded_again_test import (
    ROW,
    SONG,
    download,
    files,
    refuse,
)
from ritmelli.storage.shelf.downloads_test import save
from ritmelli.storage.shelf.file import STARTS

NAME = f"{SONG.id}.webm"
WAITING = {NAME, f"{NAME}.deleted"}
SAVED_AT = 10**18


def closed_too_soon(folder: Path) -> Path:
    """The app closed while it still held the file of a deleted song."""
    run.opened(folder, State())
    download(folder, NAME)
    audio = folder / "library" / NAME
    os.utime(audio, ns=(SAVED_AT, SAVED_AT))
    save()
    run.delete_audio(DeleteAudio(SONG.id, in_use=True), list[Event]().append)
    assert files(folder) == WAITING
    return audio


def test_the_file_goes_at_the_next_start_and_what_takes_its_name_later_stays(
    tmp_path: Path,
) -> None:
    for gone_already in (False, True):
        audio = closed_too_soon(tmp_path)
        deleted_at = audio.stat().st_mtime_ns
        if gone_already:
            audio.unlink()
        save(DownloadAsked("youtube:fixture0002", "Other"))
        run.opened(tmp_path, State())
        assert files(tmp_path) == set()

        audio.write_text("copy")
        os.utime(audio, ns=(deleted_at, deleted_at))
        run.opened(tmp_path, State())
        assert files(tmp_path) == {NAME}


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


def test_a_copy_put_back_with_the_date_of_the_song_and_a_file_of_the_person_stay(
    tmp_path: Path,
) -> None:
    audio = closed_too_soon(tmp_path)
    audio.write_text(NAME)
    os.utime(audio, ns=(SAVED_AT, SAVED_AT))
    audio.with_name("song.deleted").write_text("song")
    run.opened(tmp_path, State())
    assert files(tmp_path) == {NAME, "song.deleted"}


def test_the_file_waits_for_each_download_that_may_bring_its_song_back(
    tmp_path: Path,
) -> None:
    for song in (SONG.id, "https://downloads.example.com/song.mp3"):
        closed_too_soon(tmp_path)
        save(DownloadAsked(f"youtube:{song}", "Song"))
        for _ in range(int(STARTS)):
            run.opened(tmp_path, State())
            assert files(tmp_path) == WAITING
            save()
        run.opened(tmp_path, State())
        assert files(tmp_path) == set()


def test_a_file_that_a_record_cites_at_the_next_start_stays(tmp_path: Path) -> None:
    here = tmp_path / "library"
    unread: Json = {"id": "fixture0002", "file": NAME.upper()}
    empty: dict[str, Json] = {"version": 1, "records": [], "imported": []}
    cases: tuple[tuple[str, Json, set[str]], ...] = (
        ("shelf.json", {**empty, "records": [ROW | {"file": NAME}]}, {NAME}),
        ("shelf.json", {**empty, "records": [unread]}, WAITING),
        ("library.json", [ROW | {"file": NAME}], {NAME}),
    )
    for name, data, kept in cases:
        closed_too_soon(tmp_path)
        disk.write(here / name, data)
        run.opened(tmp_path, State())
        assert files(tmp_path) == kept
        disk.write(here / "shelf.json", empty)


def test_no_file_goes_until_the_shelf_file_opens(tmp_path: Path) -> None:
    closed_too_soon(tmp_path)
    shelf = tmp_path / "library" / "shelf.json"
    whole = shelf.read_bytes()
    shelf.write_bytes(whole[:-1])
    state, _ = run.opened(tmp_path, State())
    assert state[LibraryState].unread == ("library/shelf.json",)
    assert files(tmp_path) == WAITING
    shelf.write_bytes(whole)
    run.opened(tmp_path, State())
    assert files(tmp_path) == set()
