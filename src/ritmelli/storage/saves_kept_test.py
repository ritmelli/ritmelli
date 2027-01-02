import os
from pathlib import Path

import pytest

from ritmelli.storage import disk
from ritmelli.storage.saves_test import FILES, SETTINGS, save
from ritmelli.storage.shelf.downloaded_again_test import refuse
from ritmelli.storage.start import load

CUT = b'{"version": 1, "val'
OTHER = CUT + b"\r\n"


def opened(folder: Path, /) -> Path:
    file = folder / SETTINGS
    if not file.exists():
        disk.write(file, {"version": 1, "values": {"mix.volume": 0.4}})
    load((*FILES,), folder)
    return file


def chosen(level: float, file: Path, /) -> bool:
    save("mix.volume", level, [])
    return disk.read(file) == {"version": 1, "values": {"mix.volume": level}}


def copies(file: Path, /) -> dict[str, bytes]:
    return {
        each.name.removeprefix("settings.unopened-"): each.read_bytes()
        for each in file.parent.iterdir()
        if each != file
    }


def refuse_three(patch: pytest.MonkeyPatch, *, of_itself: bool) -> list[int]:
    """Refuses the swap three times. The swap of the file with itself counts when
    of_itself is true, and goes through when it is not."""
    swap, left = os.replace, [1, 2, 3]

    def held(source: str | Path, target: Path) -> None:
        if left and (of_itself or source != target):
            left.pop()
            refuse()
        swap(source, target)

    patch.setattr(os, "replace", held)
    return left


def test_each_content_the_run_neither_opened_nor_wrote_is_kept_once_byte_for_byte(
    tmp_path: Path,
) -> None:
    file = opened(tmp_path)
    newer = disk.encoded({"version": 2, "values": {"mix.volume": 0.9}})
    edited = disk.encoded({"version": 1, "values": {"mix.volume": 0.9}})
    for found in (CUT, OTHER, b"\xff", b"", newer, CUT, edited):
        file.write_bytes(found)
        assert chosen(0.3, file), found
        assert chosen(0.2, file), found
    assert chosen(0.1, opened(tmp_path))

    kept = (CUT, OTHER, b"\xff", b"", newer, edited)
    assert copies(file) == {f"{n}.json": each for n, each in enumerate(kept, 1)}


def test_a_file_no_one_can_read_gets_one_name_however_often_its_swap_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = opened(tmp_path)
    for found in (CUT, OTHER):
        file.write_bytes(found)
        with monkeypatch.context() as patched:
            left = refuse_three(patched, of_itself=False)
            patched.setattr(Path, "read_bytes", refuse)
            save("mix.volume", 0.3, [])
        assert left == []

    assert copies(file) == {"1.json": CUT, "2.json": OTHER}


def test_a_save_that_waits_reads_each_copy_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = opened(tmp_path)
    read_bytes, reads = Path.read_bytes, list[str]()

    def read(path: Path) -> bytes:
        reads.append(path.name)
        return read_bytes(path)

    for found in (CUT, OTHER):
        file.write_bytes(found)
        assert chosen(0.3, file)
    file.write_bytes(OTHER)
    refuse_three(monkeypatch, of_itself=False)
    monkeypatch.setattr(Path, "read_bytes", read)
    assert chosen(0.2, file)

    names = [f"settings.unopened-{n}.json" for n in (1, 2)]
    assert [name for name in reads if name != file.name] == names
    assert copies(file) == {"1.json": CUT, "2.json": OTHER}


def test_a_file_that_another_program_holds_gets_its_copy_only_once_it_lets_go(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file, read_bytes = opened(tmp_path), Path.read_bytes

    def unread(path: Path) -> bytes:
        if left:
            refuse()
        return read_bytes(path)

    for found in (file.read_bytes(), CUT):
        file.write_bytes(found)
        with monkeypatch.context() as patched:
            patched.setattr(os, "replace", refuse)
            patched.setattr(disk.time, "sleep", float)
            with pytest.raises(PermissionError, match="held by another program"):
                save("mix.volume", 0.3, [])
        assert (file.read_bytes(), copies(file)) == (found, {})
        with monkeypatch.context() as patched:
            left = refuse_three(patched, of_itself=True)
            patched.setattr(Path, "read_bytes", unread)
            assert chosen(0.3, file)
        assert left == []
    assert copies(file) == {"1.json": CUT}


def test_a_file_that_goes_away_before_its_copy_is_made_takes_the_choice_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file, swap = opened(tmp_path), os.replace

    def gone(source: str | Path, target: Path) -> None:
        if source == target:
            file.unlink()
        swap(source, target)

    file.write_bytes(CUT)
    monkeypatch.setattr(os, "replace", gone)
    assert chosen(0.3, file)
    assert copies(file) == {}


def test_with_no_links_the_choice_goes_first_and_then_a_copy_of_what_was_read_last(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file, fsync, swap = opened(tmp_path), os.fsync, os.replace
    later = [file.read_bytes()]

    def no_links(*_: object) -> None:
        raise OSError(22, "The disk has no links")

    def changed_once(source: str | Path, target: Path) -> None:
        if source != target and later:
            file.write_bytes(later.pop())
            refuse()
        swap(source, target)

    def full_after_the_choice(descriptor: int) -> None:
        fsync(descriptor)
        if isinstance(disk.read(file), dict):
            raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "link", no_links)
    monkeypatch.setattr(os, "replace", changed_once)
    file.write_bytes(CUT)
    assert chosen(0.3, file)
    assert copies(file) == {}

    for broken in ((os, "fsync", full_after_the_choice), (Path, "read_bytes", refuse)):
        file.write_bytes(CUT)
        with monkeypatch.context() as patched:
            patched.setattr(*broken)
            save("mix.volume", 0.2, [])
        assert copies(file) == {}, broken

    later.append(OTHER)
    file.write_bytes(CUT)
    assert chosen(0.1, file)
    assert copies(file) == {"1.json": OTHER}
