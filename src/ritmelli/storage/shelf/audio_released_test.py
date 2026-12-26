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
    gone = SaveShelf((), deleted=("fixture0001",))
    for saved in (gone, SaveShelf((NEW,)), gone):
        run.save_shelf(saved, events.append)
    run.delete_audio(DeleteAudio("fixture0001", in_use=True), events.append)
    run.save_shelf(SaveShelf(()), events.append)
    held = audio.exists()
    run.audio_released(AudioReleased(str(audio.with_name("b.webm"))), events.append)
    kept = audio.exists()
    run.audio_released(AudioReleased(str(audio).upper()), events.append)
    left = audio.exists()
    audio.write_text("fixture0001.webm")
    run.audio_released(AudioReleased(str(audio).upper()), events.append)

    assert events == [AudioFound(find, str(audio))]
    assert (held, kept, left, audio.exists()) == (True, True, False, True)


def test_a_record_back_on_the_shelf_before_the_release_keeps_its_file(
    tmp_path: Path,
) -> None:
    audio = tmp_path / "library" / "fixture0001.webm"
    events: list[Event] = []
    run.opened(tmp_path, State())
    run.save_shelf(SaveShelf((NEW,), (BARE,)), events.append)
    audio.write_text("fixture0001.webm")
    run.save_shelf(SaveShelf((), deleted=("fixture0001",)), events.append)
    run.delete_audio(DeleteAudio("fixture0001", in_use=True), events.append)
    run.save_shelf(SaveShelf((NEW,)), events.append)
    run.audio_released(AudioReleased(str(audio)), events.append)

    assert audio.read_text("utf-8") == "fixture0001.webm"


def test_a_record_back_on_a_shelf_that_was_not_saved_keeps_its_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(*_: object) -> None:
        raise OSError(28, "no space left")

    audio = tmp_path / "library" / "fixture0001.webm"
    events: list[Event] = []
    run.opened(tmp_path, State())
    run.save_shelf(SaveShelf((NEW,), (BARE,)), events.append)
    for _ in range(2):
        audio.unlink(missing_ok=True)
        run.save_shelf(SaveShelf((NEW,)), events.append)
        audio.write_text("fixture0001.webm")
        os.utime(audio, (1, 1))
        run.save_shelf(SaveShelf((), deleted=("fixture0001",)), events.append)
    with monkeypatch.context() as held:
        held.setattr(disk, "write", full)
        with pytest.raises(OSError):
            run.save_shelf(SaveShelf((NEW,)), events.append)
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
