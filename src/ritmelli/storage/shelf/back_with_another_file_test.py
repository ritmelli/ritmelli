import os
from pathlib import Path

import pytest

from ritmelli.features.library.state import Record
from ritmelli.kernel import Event, State
from ritmelli.storage.effects import AudioFile, AudioReleased, DeleteAudio, SaveShelf
from ritmelli.storage.shelf import run
from ritmelli.storage.shelf.deletions_in_doubt_test import AGAIN, hold
from ritmelli.storage.shelf.deletions_test import LINK, SAVED_AT, refuse_write
from ritmelli.storage.shelf.deletions_test import NAME as OLD
from ritmelli.storage.shelf.deletions_undo_test import end_undo
from ritmelli.storage.shelf.deletions_unlisted_test import refuse_a_look
from ritmelli.storage.shelf.downloaded_again_test import (
    SONG,
    download,
    files,
    plays,
    refuse,
)
from ritmelli.storage.shelf.downloads_test import save

NEW = f"{SONG.id}.m4a"
MARK = f"{OLD}.deleted"


def delete_audio(in_use: bool, record: str = SONG.id) -> None:
    run.delete_audio(DeleteAudio(record, in_use), list[Event]().append)
    end_undo(record)


def release(folder: Path, name: str) -> None:
    stream = str(folder / "library" / name)
    run.audio_released(AudioReleased(stream), list[Event]().append)


def back(name: str) -> None:
    saved = SaveShelf((SONG,), (AudioFile(SONG.id, name),))
    run.save_shelf(saved, list[Event]().append)


def asked_again(folder: Path) -> None:
    """The song was deleted under analysis, which still reads its file."""
    run.opened(folder, State())
    download(folder, OLD)
    save()
    save(AGAIN)


def back_while_its_first_file_plays(folder: Path) -> None:
    run.opened(folder, State())
    download(folder, OLD)
    assert plays() == OLD
    save()
    delete_audio(in_use=True)
    save(AGAIN)
    download(folder, NEW)


def test_a_song_deleted_twice_while_its_first_file_plays_leaves_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for in_use, new_plays in ((False, False), (True, False), (True, True)):
        back_while_its_first_file_plays(tmp_path)
        assert not new_plays or plays() == NEW
        save()
        delete_audio(in_use)
        waits = {NEW, f"{NEW}.deleted"} if new_plays else set[str]()
        assert files(tmp_path) == {OLD, MARK, *waits}
        release(tmp_path, OLD)
        assert files(tmp_path) == waits
        release(tmp_path, NEW)
        assert files(tmp_path) == set()

    back_while_its_first_file_plays(tmp_path)
    assert plays() == NEW
    save()
    delete_audio(in_use=True)
    save(AGAIN)
    assert files(tmp_path) == {OLD, MARK, NEW}
    back(OLD)
    save()
    delete_audio(in_use=True)
    assert files(tmp_path) == {OLD, MARK, NEW, f"{NEW}.deleted"}
    release(tmp_path, OLD)
    download(tmp_path, OLD)
    save()
    delete_audio(in_use=True)
    assert files(tmp_path) == {NEW, f"{NEW}.deleted"}

    back_while_its_first_file_plays(tmp_path)
    save()
    with monkeypatch.context() as patch:
        refuse_a_look(patch, "stat", tmp_path / "library" / NEW)
        delete_audio(in_use=True)
    release(tmp_path, OLD)
    assert files(tmp_path) == set()

    back_while_its_first_file_plays(tmp_path)
    refuse_write(monkeypatch, "shelf.json")
    with pytest.raises(PermissionError):
        save()
    delete_audio(in_use=True)
    assert files(tmp_path) == {OLD, MARK, NEW, f"{NEW}.deleted"}


def test_a_song_back_before_its_analysis_ends_loses_the_file_that_nothing_reads_then(
    tmp_path: Path,
) -> None:
    for on_deck in (False, True):
        asked_again(tmp_path)
        download(tmp_path, NEW)
        save()
        delete_audio(in_use=on_deck)
        waits = {OLD, MARK, NEW, f"{NEW}.deleted"} if on_deck else set[str]()
        assert files(tmp_path) == waits
        release(tmp_path, OLD)
        release(tmp_path, NEW)
        assert files(tmp_path) == set()

        asked_again(tmp_path)
        download(tmp_path, NEW)
        delete_audio(in_use=False, record="fixture0002")
        assert files(tmp_path) == {OLD, MARK, NEW}
        delete_audio(in_use=on_deck)
        assert files(tmp_path) == ({OLD, MARK, NEW} if on_deck else {NEW})
        release(tmp_path, OLD)
        assert files(tmp_path) == {NEW}
        delete_audio(in_use=True)
        download(tmp_path, OLD)
        assert (plays(), files(tmp_path)) == (NEW, {NEW})
        save()
        release(tmp_path, NEW)
        assert files(tmp_path) == {NEW, f"{NEW}.deleted"}
        delete_audio(in_use=False)


def test_the_first_file_goes_at_the_next_start_when_the_app_closes_before_it_can(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = Record("fixture0002", "Other", None, None, None, None, "2000")
    of_other = (AudioFile(other.id, "other.webm"),)
    run.opened(tmp_path, State())
    download(tmp_path, OLD)
    (tmp_path / "library" / "other.webm").touch()
    run.save_shelf(SaveShelf((SONG, other), of_other), list[Event]().append)
    save()
    save(LINK)
    download(tmp_path, NEW)
    with monkeypatch.context() as patch:
        hold(patch, "unlink")
        asked = SaveShelf((SONG,), asked=(LINK,))
        run.save_shelf(asked, list[Event]().append)
    run.opened(tmp_path, State())
    assert (plays(), files(tmp_path)) == (NEW, {NEW, "other.webm"})


def test_the_first_file_stays_until_the_disk_has_the_song_with_one_that_is_there(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked_again(tmp_path)
    refuse_write(monkeypatch, "shelf.json")
    with pytest.raises(PermissionError):
        download(tmp_path, NEW)
    monkeypatch.undo()
    delete_audio(in_use=False)
    run.opened(tmp_path, State())
    assert files(tmp_path) == {OLD, NEW}

    for name in ("shelf.json", OLD, NEW):
        (tmp_path / "library" / name).unlink()
    asked_again(tmp_path)
    back(NEW)
    delete_audio(in_use=False)
    assert files(tmp_path) == {OLD}

    (tmp_path / "library" / "shelf.json").unlink()
    (tmp_path / "library" / "library.json").write_bytes(b"[")
    asked_again(tmp_path)
    download(tmp_path, NEW)
    delete_audio(in_use=False)
    assert files(tmp_path) == {OLD, NEW}
    delete_audio(in_use=True)
    save()
    release(tmp_path, NEW)
    assert files(tmp_path) == {OLD, NEW, f"{NEW}.deleted"}


def test_a_file_that_the_song_did_not_leave_or_has_again_stays_and_is_not_noted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked_again(tmp_path)
    back(OLD)
    assert files(tmp_path) == {OLD}
    save()
    save(AGAIN)
    os.utime(tmp_path / "library" / OLD, ns=(SAVED_AT, SAVED_AT))
    download(tmp_path, NEW)
    assert files(tmp_path) == {OLD, NEW}
    delete_audio(in_use=False)
    assert files(tmp_path) == {OLD, NEW}

    (tmp_path / "library" / MARK).write_text("theirs")
    save()
    download(tmp_path, OLD)
    save()
    download(tmp_path, NEW)
    assert (tmp_path / "library" / MARK).read_text("utf-8") == "theirs"

    (tmp_path / "library" / MARK).unlink()
    (tmp_path / "library" / "shelf.json").unlink()
    monkeypatch.setattr(os, "utime", refuse)
    asked_again(tmp_path)
    download(tmp_path, NEW)
    delete_audio(in_use=False)
    assert files(tmp_path) == {OLD, NEW}


def test_a_save_ends_when_the_deletion_cannot_be_noted_and_the_next_one_notes_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked_again(tmp_path)
    refuse_write(monkeypatch, MARK)
    download(tmp_path, NEW)
    monkeypatch.undo()
    assert files(tmp_path) == {OLD, NEW}
    run.save_shelf(SaveShelf((SONG,)), list[Event]().append)
    assert files(tmp_path) == {OLD, MARK, NEW}
