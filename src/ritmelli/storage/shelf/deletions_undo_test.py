import os
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from ritmelli.kernel import Event, State
from ritmelli.storage.effects import AudioReleased, DeleteAudio, EndUndo, SaveShelf
from ritmelli.storage.shelf import run
from ritmelli.storage.shelf.deletions_in_doubt_test import AGAIN
from ritmelli.storage.shelf.deletions_test import LINK, NAME, WAITING, refuse_write
from ritmelli.storage.shelf.downloaded_again_test import SONG, download, files, plays
from ritmelli.storage.shelf.downloads_test import save

UNDO = f"{NAME}.undo"
NOTE = f"{UNDO}.deleted"
WAITS = {UNDO, NOTE}
M4A = f"{SONG.id}.m4a"


def delete_audio(in_use: bool = False) -> None:
    run.delete_audio(DeleteAudio(SONG.id, in_use), list[Event]().append)


def end_undo(record: str = SONG.id) -> None:
    run.end_undo(EndUndo(record), list[Event]().append)


def back() -> None:
    run.save_shelf(SaveShelf((SONG,)), list[Event]().append)


def held(folder: Path) -> Path:
    """The song left the shelf while its analysis reads the file."""
    run.opened(folder, State())
    download(folder, NAME)
    audio = folder / "library" / NAME
    audio.write_text("old")
    assert plays() == "old"
    save()
    return audio


def waits(folder: Path) -> Path:
    audio = held(folder)
    delete_audio()
    return audio.with_name(UNDO)


def refuse(patch: pytest.MonkeyPatch, path: Path, error: Any, *calls: str) -> None:
    for call in calls:
        real: Any = getattr(Path, call)

        def tried(self: Path, *given: Any, real: Any = real, **named: Any) -> Any:
            if self == path:
                raise error
            return real(self, *given, **named)

        patch.setattr(Path, call, tried)


def test_a_file_let_go_before_the_undo_ends_waits_for_it_and_one_let_go_later_goes(
    tmp_path: Path,
) -> None:
    for on_deck in (False, True):
        for late in (False, True):
            audio = held(tmp_path)
            if on_deck:
                delete_audio(in_use=True)
            if late:
                end_undo()
            assert files(tmp_path) == WAITING
            if on_deck:
                run.audio_released(AudioReleased(str(audio)), list[Event]().append)
            else:
                delete_audio()
            end_undo("fixture0002")
            assert files(tmp_path) == (set() if late else WAITS)
            end_undo()
            assert files(tmp_path) == set()


def test_the_file_goes_at_the_next_start_when_the_app_ends_or_cannot_delete_it_before(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, error in ((f"{NAME}.deleted", SystemExit()), (NAME, PermissionError())):
        path = waits(tmp_path).with_name(name)
        download(tmp_path, NAME)
        save()
        refuse(monkeypatch, path, error, "replace", "unlink")
        with pytest.raises(type(error)):
            delete_audio()
        monkeypatch.undo()
        run.opened(tmp_path, State())
        assert files(tmp_path) == set()


def test_a_new_download_never_meets_the_file_that_waits_and_waits_in_its_place_later(
    tmp_path: Path,
) -> None:
    for asked in (AGAIN, LINK):
        kept = waits(tmp_path)
        save(asked)
        assert files(tmp_path) == WAITS
        download(tmp_path, NAME)
        assert (plays(), kept.read_text("utf-8")) == (NAME, "old")
        save()
        delete_audio()
        assert (files(tmp_path), kept.read_text("utf-8")) == (WAITS, NAME)


def test_a_song_back_on_the_shelf_gets_its_last_file_and_not_over_a_newer_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    start = partial(run.opened, tmp_path, State())
    for *held_in, later in ((back, back), (back, end_undo), (back, end_undo, start)):
        refuse(monkeypatch, waits(tmp_path), PermissionError(), "replace")
        for step in held_in:
            step()
        monkeypatch.undo()
        assert plays() == ""
        later()
        end_undo()
        assert (plays(), files(tmp_path) - WAITING) == ("old", set())

    waits(tmp_path).unlink()
    back()
    end_undo()
    assert (plays(), files(tmp_path)) == ("", set())

    waits(tmp_path).with_name(NAME).write_text("new")
    back()
    assert (plays(), files(tmp_path)) == ("new", {NAME, *WAITS})
    end_undo()
    assert files(tmp_path) == {NAME}

    waits(tmp_path)
    download(tmp_path, M4A)
    save()
    delete_audio(in_use=True)
    assert files(tmp_path) == {M4A, f"{M4A}.deleted", *WAITS}
    delete_audio()
    refuse_write(monkeypatch, "shelf.json")
    with pytest.raises(PermissionError):
        back()
    monkeypatch.undo()
    assert (plays(), files(tmp_path)) == (M4A, {M4A, f"{M4A}.deleted", *WAITS})
    run.opened(tmp_path, State())
    assert files(tmp_path) == set()


def test_the_file_goes_at_once_when_the_name_it_would_wait_under_cannot_be_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "library").mkdir()
    for name in (UNDO, NOTE):
        theirs = tmp_path / "library" / name
        theirs.write_text("theirs")
        waits(tmp_path)
        back()
        end_undo()
        assert (files(tmp_path), theirs.read_text("utf-8")) == ({name}, "theirs")
        theirs.unlink()

    theirs = waits(tmp_path)
    theirs.write_text("theirs")
    os.utime(theirs, (1, 1))
    download(tmp_path, NAME)
    save()
    delete_audio()
    end_undo()
    assert (files(tmp_path), theirs.read_text("utf-8")) == ({UNDO}, "theirs")
    theirs.unlink()

    refuse_write(monkeypatch, NOTE)
    waits(tmp_path)
    assert files(tmp_path) == set()
