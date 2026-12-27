import os
import shutil
import sys
from dataclasses import asdict
from errno import EACCES, ENOSPC
from pathlib import Path
from unittest.mock import DEFAULT, Mock

import pytest

from ritmelli.features.library.state import DownloadAsked, Record
from ritmelli.kernel import Event, State
from ritmelli.kernel.codec import Json
from ritmelli.storage import disk
from ritmelli.storage.effects import AudioFile, AudioReleased, DeleteAudio, SaveShelf
from ritmelli.storage.shelf import run
from ritmelli.storage.shelf.file import WaitingFile

ONE = "fixture0001"
TWO = "fixture0002"
events: list[Event] = []


def saved(folder: Path, *names: str) -> tuple[Record, ...]:
    library = folder / "library"
    library.mkdir(exist_ok=True)
    run.opened(folder, State())
    for name in names:
        (library / f"{name}.webm").write_text(name, "utf-8")
        os.utime(library / f"{name}.webm", (1, 1))
    files = tuple(AudioFile(name, f"{name}.webm") for name in names)
    shelf = tuple(Record(e, "T", None, None, None, None, "2000") for e in names)
    run.save_shelf(SaveShelf(shelf, files), events.append)
    return shelf


def deleted(folder: Path, *names: str) -> Path:
    saved(folder, *names)
    run.save_shelf(SaveShelf((), waiting=names), events.append)
    return folder / "library"


def there(library: Path, /) -> set[str]:
    return {path.stem for path in library.glob("*.webm")}


def test_a_start_deletes_only_the_files_that_a_delete_left_and_nothing_needs(
    tmp_path: Path,
) -> None:
    names = ("gone", "named", "in_v070", "aside", "longer", "newer", "asked", "missing")
    library = deleted(tmp_path, *names)
    shelf, loose = disk.read(library / "shelf.json"), tmp_path / "loose.webm"
    loose.write_text("loose", "utf-8")
    os.utime(loose, ns=(1, 1))
    outside: Json = asdict(WaitingFile("../loose.webm", 5, 1, loose.stat().st_ino))
    assert isinstance(shelf, dict)
    listed = shelf["waiting"]
    assert isinstance(listed, list)
    shelf["waiting"] = [*listed, "gone.webm", {"file": "gone.webm"}, outside]
    row: Json = {"id": "n", "title": "N", "added": "2000", "file": "Named.webm"}
    shelf["records"] = [row, "row", {"id": 7, "file": "aside.webm"}]
    shelf["downloads"] = [{"ref": "youtube:Asked", "label": "A", "starts": 0}]
    disk.write(library / "shelf.json", shelf)
    disk.write(library / "library.json", {})
    run.opened(tmp_path, State())
    assert there(library) == {*names}
    old: Json = [{"id": "x", "title": "X", "added": "2000", "file": "IN_V070.webm"}]
    disk.write(library / "library.json", old)
    (library / "longer.webm").write_text("another file", "utf-8")
    os.utime(library / "newer.webm", (2, 2))
    (library / "missing.webm").unlink()
    run.opened(tmp_path, State())
    assert (there(library), loose.exists()) == ({*names} - {"gone", "missing"}, True)
    assert disk.read(library / "shelf.json") == shelf
    run.save_shelf(SaveShelf(()), events.append)
    assert (library / "shelf.json").read_text("utf-8").count('"modified"') == 1


def test_a_file_stays_while_a_download_asked_for_may_be_of_its_song(
    tmp_path: Path,
) -> None:
    for ref in (f"youtube:{ONE}", "youtube:https://e.com/live/a"):
        library, asked = deleted(tmp_path, ONE), (DownloadAsked(ref, "T"),)
        run.save_shelf(SaveShelf((), asked=asked), events.append)
        run.delete_audio(DeleteAudio(ONE, in_use=True), events.append)
        run.audio_released(AudioReleased(str(library / f"{ONE}.webm")), events.append)
        for _ in range(3):
            run.opened(tmp_path, State())
            assert there(library) == {ONE}
            run.save_shelf(SaveShelf(()), events.append)
        run.opened(tmp_path, State())
        assert there(library) == set()


def test_a_file_that_is_held_stays_listed_until_a_start_deletes_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    library = deleted(tmp_path, ONE, TWO)
    listed = disk.read(library / "shelf.json")

    def held(path: Path) -> None:
        if path.stem == ONE:
            raise PermissionError(EACCES, "held")
        os.unlink(path)

    with monkeypatch.context() as holding:
        holding.setattr(Path, "unlink", held)
        with pytest.raises(PermissionError):
            run.delete_audio(DeleteAudio(ONE, in_use=False), events.append)
        note = f"library/{ONE}.webm waits for the next start. [Errno 13] held"
        assert (run.delete_waiting(), there(library)) == ((note,), {ONE})
        assert run.opened(tmp_path, State())[1] == (note,)
    assert disk.read(library / "shelf.json") == listed
    run.opened(tmp_path, State())
    assert there(library) == set()
    run.save_shelf(SaveShelf(()), events.append)
    assert "waiting" not in (library / "shelf.json").read_text("utf-8")


def test_a_file_goes_before_the_disk_says_its_record_left_only_to_make_room(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    library = tmp_path / "library"
    for code in (EACCES, ENOSPC):
        saved(tmp_path, ONE)
        with monkeypatch.context() as refusing:
            refusing.setattr(disk, "write", Mock(side_effect=OSError(code, "refused")))
            with pytest.raises(OSError, match="refused"):
                run.save_shelf(SaveShelf((), waiting=(ONE,)), events.append)
        assert (run.delete_waiting(), there(library)) == ((), {ONE})
        run.delete_audio(DeleteAudio(ONE, in_use=False), events.append)
        assert there(library) == ({ONE} if code == EACCES else set())


def test_a_file_replaced_or_wanted_again_stays_also_if_the_disk_refuses_to_hear_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    names = ("held", ONE, TWO, "third", "replaced")
    shelf, library = saved(tmp_path, *names), tmp_path / "library"
    copy = shutil.copy2(library / "replaced.webm", tmp_path)
    run.save_shelf(SaveShelf((), waiting=names), events.append)
    os.replace(copy, library / "replaced.webm")
    run.save_shelf(SaveShelf((), waiting=("replaced",)), events.append)
    run.delete_audio(DeleteAudio("replaced", in_use=False), events.append)
    asked = (DownloadAsked(f"youtube:{TWO}", "T"),)
    wanted = SaveShelf((*shelf[:2], shelf[4]), asked=asked)
    dated = Mock(wraps=os.utime, side_effect=(OSError("held"), DEFAULT, DEFAULT))
    with monkeypatch.context() as refusing:
        refusing.setattr(disk, "write", Mock(side_effect=OSError(EACCES, "refused")))
        refusing.setattr(os, "utime", dated)
        with pytest.raises(OSError, match="refused"):
            run.save_shelf(wanted, events.append)
    assert (library / "replaced.webm").stat().st_mtime == 1
    (library / "held.webm").unlink()
    run.opened(tmp_path, State())
    assert there(library) == {ONE, TWO, "replaced"}


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows refuses this delete")
def test_a_file_that_windows_holds_open_goes_at_the_next_start(tmp_path: Path) -> None:
    audio = deleted(tmp_path, ONE) / f"{ONE}.webm"
    copy = shutil.copy2(audio, tmp_path)
    with audio.open("rb"):
        assert (len(run.delete_waiting()), audio.exists()) == (1, True)
    run.opened(tmp_path, State())
    assert not audio.exists()
    shutil.copy2(copy, audio)
    run.opened(tmp_path, State())
    assert audio.exists()
