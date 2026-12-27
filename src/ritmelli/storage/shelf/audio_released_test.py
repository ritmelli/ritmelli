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


@pytest.mark.parametrize("released_first", (True, False))
def test_a_song_saved_again_under_another_name_plays_whenever_the_old_file_goes(
    tmp_path: Path, released_first: bool
) -> None:
    here, events = tmp_path / "library", list[Event]()

    def save(name: str) -> None:
        (here / name).write_text(name)
        files = (AudioFile("fixture0001", name),)
        run.save_shelf(SaveShelf((NEW,), files), events.append)

    run.opened(tmp_path, State())
    here.mkdir()
    save("1.webm")
    run.save_shelf(SaveShelf(()), events.append)
    run.delete_audio(DeleteAudio("fixture0001", in_use=True), events.append)
    if not released_first:
        save("2.webm")
    run.audio_released(AudioReleased(str(here / "1.webm")), events.append)
    if released_first:
        save("2.webm")
    save("3.webm")
    run.find_audio(FindAudio("fixture0001"), events.append)

    assert events == [AudioFound(FindAudio("fixture0001"), str(here / "2.webm"))]
    assert [each.name for each in here.glob("*.webm")] == ["2.webm"]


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
