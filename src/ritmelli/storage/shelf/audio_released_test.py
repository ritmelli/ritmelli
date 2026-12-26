import os
from pathlib import Path

import pytest

from ritmelli.features.library.state import Record
from ritmelli.kernel import Event, State
from ritmelli.storage import disk
from ritmelli.storage.effects import (
    AudioFile,
    AudioFound,
    AudioReleased,
    DeleteAudio,
    FindAudio,
    SaveShelf,
)
from ritmelli.storage.shelf import run
from ritmelli.storage.shelf.waiting_test import hold

NEW = Record("fixture0001", "New", None, None, None, None, "2000")
BARE = AudioFile("fixture0001", "fixture0001.webm")


def test_a_record_deleted_in_use_goes_at_the_release_of_its_own_stream_once(
    tmp_path: Path,
) -> None:
    audio = tmp_path / "library" / "fixture0001.webm"
    find = FindAudio("fixture0001")
    events: list[Event] = []
    run.opened(tmp_path, State())
    run.save_shelf(SaveShelf((NEW,), (BARE,)), events.append)
    audio.write_text("fixture0001.webm")
    run.find_audio(find, events.append)
    run.save_shelf(SaveShelf(()), events.append)
    run.delete_audio(DeleteAudio("fixture0001", in_use=True), events.append)
    held = audio.exists()
    run.audio_released(AudioReleased(str(audio.with_name("b.webm"))), events.append)
    kept = audio.exists()
    run.audio_released(AudioReleased(str(audio).upper()), events.append)
    gone = not audio.exists()
    audio.write_text("fixture0001.webm")
    run.audio_released(AudioReleased(str(audio).upper()), events.append)

    assert events == [AudioFound(find, str(audio))]
    assert (held, kept, gone, audio.exists()) == (True, True, True, True)


def test_a_record_back_on_the_shelf_before_the_release_keeps_its_file(
    tmp_path: Path,
) -> None:
    audio = tmp_path / "library" / "fixture0001.webm"
    events: list[Event] = []
    run.opened(tmp_path, State())
    run.save_shelf(SaveShelf((NEW,), (BARE,)), events.append)
    audio.write_text("fixture0001.webm")
    run.save_shelf(SaveShelf(()), events.append)
    run.delete_audio(DeleteAudio("fixture0001", in_use=True), events.append)
    run.save_shelf(SaveShelf((NEW,)), events.append)
    run.audio_released(AudioReleased(str(audio)), events.append)

    assert audio.read_text("utf-8") == "fixture0001.webm"


def test_a_record_back_on_a_shelf_that_was_not_saved_keeps_its_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    audio = tmp_path / "library" / "fixture0001.webm"
    events: list[Event] = []
    run.opened(tmp_path, State())
    for _ in range(2):
        run.save_shelf(SaveShelf((NEW,), (BARE,)), events.append)
        audio.write_text("fixture0001.webm")
        os.utime(audio, (1, 1))
        run.save_shelf(SaveShelf((), waiting=("fixture0001",)), events.append)
        audio.unlink()
    audio.write_text("fixture0001.webm")
    os.utime(audio, (1, 1))
    hold(monkeypatch, "shelf.json")
    with pytest.raises(PermissionError):
        run.save_shelf(SaveShelf((NEW,)), events.append)
    hold(monkeypatch)
    run.opened(tmp_path, State())

    assert audio.read_text("utf-8") == "fixture0001.webm"


def test_a_delete_in_use_raises_at_once_when_the_shelf_file_did_not_open(
    tmp_path: Path,
) -> None:
    here = tmp_path / "library"
    disk.write(here / "shelf.json", {"version": 2, "records": [], "imported": []})
    events: list[Event] = []
    run.opened(tmp_path, State())
    with pytest.raises(RuntimeError) as refused:
        run.delete_audio(DeleteAudio("fixture0001", in_use=True), events.append)

    assert str(refused.value) == (
        "no audio file is deleted in this run: library/shelf.json does not open: its version 2 is newer than 1. It is kept as it is, and the shelf is not saved in this run"
    )
