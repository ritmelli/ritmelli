import json
import os
import shutil
from dataclasses import replace
from errno import EACCES, ENOSPC
from os import utime
from pathlib import Path
from platform import system
from unittest.mock import DEFAULT, Mock, patch

import pytest

from ritmelli.features.library.state import DownloadAsked, LibraryState, Record
from ritmelli.kernel import State
from ritmelli.storage import disk, effects
from ritmelli.storage.effects import AudioFile, DeleteAudio, SaveShelf
from ritmelli.storage.shelf import file, run

ONE = "fixture0001"
TWO = "fixture0002"
unheard = Mock(side_effect=AssertionError("none of these effects sends an event"))


def saved(folder: Path, *names: str) -> tuple[Record, ...]:
    run.opened(folder, State())
    files = tuple(AudioFile(name, f"{name}.webm") for name in names)
    shelf = tuple(Record(e, "T", None, None, None, None, "2000") for e in names)
    run.save_shelf(SaveShelf(shelf, files), unheard)
    for each in files:
        audio = folder / "library" / each.name
        audio.write_text(each.record, "utf-8")
        utime(audio, (1, 1))
    return shelf


def deleted(folder: Path, *names: str) -> Path:
    saved(folder, *names)
    run.save_shelf(SaveShelf(()), unheard)
    return folder / "library"


def refused(effect: SaveShelf, code: int = EACCES) -> None:
    with patch.object(disk, "write", side_effect=OSError(code, "refused")):
        tell = Mock()
        with pytest.raises(OSError, match="refused"):
            run.save_shelf(effect, tell)
        tell.assert_called_once_with(effects.SaveTurned("library/shelf.json", True))


def there(library: Path, /) -> set[str]:
    return {path.stem for path in library.glob("*.webm")}


def test_a_start_deletes_only_the_files_that_a_delete_left_and_nothing_needs(
    tmp_path: Path,
) -> None:
    names = ("gone", "named", "in_v070", "aside", "longer", "newer", "asked", "missing")
    library = deleted(tmp_path, *names)
    shelf = json.loads((library / "shelf.json").read_bytes())
    loose = tmp_path / "loose.webm"
    loose.hardlink_to(library / "gone.webm")
    outside = {**shelf["waiting"][0], "file": "../loose.webm"}
    shelf["waiting"].extend(["gone.webm", {"file": "gone.webm"}, outside])
    row = {"id": "n", "title": "N", "added": "2000", "file": "Named.webm"}
    shelf["records"] = [row, "row", {"id": 7, "file": "aside.webm"}]
    shelf["downloads"] = [{"ref": "youtube:Asked", "label": "A", "starts": 0}]
    disk.write(library / "shelf.json", shelf)
    disk.write(library / "library.json", [{**row, "id": "x", "file": "IN_V070.webm"}])
    (library / "longer.webm").write_text("another file", "utf-8")
    os.utime(library / "longer.webm", (1, 1))
    os.utime(library / "newer.webm", (2, 2))
    (library / "missing.webm").unlink()
    run.opened(tmp_path, State())
    assert (there(library), loose.exists()) == ({*names} - {"gone", "missing"}, True)
    assert disk.read(library / "shelf.json") == shelf
    run.save_shelf(SaveShelf(()), unheard)
    assert (library / "shelf.json").read_text("utf-8").count('"modified"') == 4


@patch("time.time_ns", lambda: 2_000_000_099)
def test_a_file_waits_for_a_possible_download(tmp_path: Path) -> None:
    def replace_after_date(path: Path, *, ns: tuple[int, int]) -> None:
        utime(path, ns=ns)
        assert path.stat().st_mtime == 2
        if path.stem == TWO:
            path.write_bytes(b"replacement")
            utime(path, (3, 3))

    for ref in (f"youtube:{ONE}", "youtube:https://e.com/live/a"):
        library, asked = deleted(tmp_path, ONE, TWO), (DownloadAsked(ref, "T"),)
        with patch.object(os, "utime", replace_after_date):
            refused(SaveShelf((), asked=asked))
        tell = Mock()
        run.save_shelf(SaveShelf(()), tell)
        tell.assert_called_once_with(effects.SaveTurned("library/shelf.json", False))
        run.delete_waiting()
        assert there(library) == ({ONE, TWO} if "/" in ref else {ONE})
        for start in range(int(file.STARTS) + 1):
            run.opened(tmp_path, State())
            assert (ONE in there(library)) == (start < file.STARTS)
            run.save_shelf(SaveShelf(()), unheard)
        assert there(library) == ({TWO} if "/" in ref else set())
        assert (b'"waiting"' in (library / "shelf.json").read_bytes()) == ("/" in ref)


def test_a_held_file_stays_listed_until_a_start_deletes_it(tmp_path: Path) -> None:
    library = deleted(tmp_path, ONE, TWO)
    listed = disk.read(library / "shelf.json")
    err = PermissionError(EACCES, "held")
    held = patch("os.rename", wraps=os.rename, side_effect=(err, DEFAULT, err, err))
    with (library / f"{ONE}.webm").open("rb") if system() == "Windows" else held:
        notes = run.delete_waiting()
        [name] = there(library)
        audio = library / f"{name}.webm"
        with pytest.raises(PermissionError) as denied:
            run.delete_audio(DeleteAudio(name, in_use=False), unheard)
        for (note,) in (notes, run.opened(tmp_path, State())[1]):
            assert note.startswith(f"library/{audio.name} waits for the next start. ")
            assert str(denied.value.strerror) in note
    assert disk.read(library / "shelf.json") == listed
    copy = shutil.copy2(audio, tmp_path)
    run.opened(tmp_path, State())
    assert list(library.iterdir()) == [library / "shelf.json"]
    os.replace(copy, audio)
    with patch.object(Path, "rename", side_effect=AssertionError):
        run.opened(tmp_path, State())
    assert audio.exists()


def test_only_a_full_disk_allows_deletion_before_the_save(tmp_path: Path) -> None:
    library = tmp_path / "library"
    for code in (EACCES, ENOSPC):
        saved(tmp_path, ONE)
        refused(SaveShelf(()), code)
        assert (run.delete_waiting(), there(library)) == ((), {ONE})
        run.delete_audio(DeleteAudio(ONE, in_use=False), unheard)
        assert there(library) == ({ONE} if code == EACCES else set())
    saved(tmp_path, ONE)
    with patch.object(Path, "is_file", side_effect=PermissionError):
        run.save_shelf(SaveShelf(()), unheard)
    assert run.opened(tmp_path, State())[0][LibraryState].shelf == ()
    assert there(library) == {ONE}


@pytest.mark.parametrize("reopen", [False, True])
def test_a_refused_save_keeps_files(tmp_path: Path, reopen: bool) -> None:
    library = tmp_path / "library"
    shelf = saved(tmp_path, "held", "back", "asked", "third", "copy", ONE, TWO)
    copy = shutil.copy2(library / "copy.webm", tmp_path)
    run.save_shelf(SaveShelf(()), unheard)
    os.replace(copy, library / "copy.webm")
    run.delete_audio(DeleteAudio("copy", in_use=False), unheard)
    with patch.object(run, "_protected", side_effect=AssertionError):
        run.save_shelf(SaveShelf(shelf[5:]), unheard)
    one, two = shelf[5:]
    if reopen:
        asked = (DownloadAsked("youtube:asked", "T"),)
        wanted = SaveShelf((*shelf[:2], shelf[4]), asked=asked)
        with patch("os.utime", wraps=utime, side_effect=(OSError(), DEFAULT, DEFAULT)):
            refused(wanted)
        assert (library / "copy.webm").stat().st_mtime == 1
        one, two = run.opened(tmp_path, State())[0][LibraryState].shelf
        assert there(library) == {ONE, TWO, "copy", "asked", "back"}
    refused(SaveShelf((one, replace(two, title="renamed"))))
    assert (library / f"{ONE}.webm").stat().st_mtime == 1
    run.opened(tmp_path, State())
    run.save_shelf(SaveShelf((two,)), unheard)
    run.delete_audio(DeleteAudio(ONE, in_use=False), unheard)
    assert there(library) == {TWO, "copy"} | ({"asked", "back"} if reopen else set())
