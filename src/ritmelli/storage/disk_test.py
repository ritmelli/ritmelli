import os
from itertools import count
from pathlib import Path

import pytest

from ritmelli.kernel.codec import Json
from ritmelli.storage import disk


def test_an_accent_and_a_lone_surrogate_are_written_in_ascii_and_read_back(
    tmp_path: Path,
) -> None:
    target = tmp_path / "Ritmelli" / "library" / "shelf.json"
    data: Json = {"title": "Caf\u00e9 \ud83d"}
    disk.write(target, data)
    assert target.read_bytes() == b'{\n "title": "Caf\\u00e9 \\ud83d"\n}'
    assert disk.read(target) == data


def test_the_temporary_file_is_born_next_to_the_target_and_does_not_stay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "shelf.json"
    swapped: list[Path] = []
    replace = os.replace

    def noted(source: str, destination: Path) -> None:
        swapped.append(Path(source))
        replace(source, destination)

    monkeypatch.setattr(os, "replace", noted)
    disk.write(target, [])
    [temporary] = swapped
    assert temporary.parent == tmp_path
    assert temporary.name.startswith("shelf.json.") and temporary.suffix == ".tmp"
    assert [path.name for path in tmp_path.iterdir()] == ["shelf.json"]


def test_every_byte_reaches_the_disk_before_the_swap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "settings.json"
    steps: list[tuple[str, int]] = []
    fsync = os.fsync
    replace = os.replace

    def synced(descriptor: int) -> None:
        steps.append(("fsync", os.fstat(descriptor).st_size))
        fsync(descriptor)

    def moved(source: str, destination: Path) -> None:
        steps.append(("replace", Path(source).stat().st_size))
        replace(source, destination)

    monkeypatch.setattr(os, "fsync", synced)
    monkeypatch.setattr(os, "replace", moved)
    disk.write(target, {"values": {"mix.volume": 0.7}})
    assert steps == [("fsync", 39), ("replace", 39)]


def test_a_swap_refused_99_times_goes_through_on_the_100th(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "phones.json"
    tries: list[str] = []
    waits: list[float] = []
    replace = os.replace

    def held(source: str, destination: Path) -> None:
        tries.append(source)
        if len(tries) < 100:
            raise PermissionError(source)
        replace(source, destination)

    monkeypatch.setattr(os, "replace", held)
    monkeypatch.setattr(disk.time, "sleep", waits.append)
    monkeypatch.setattr(disk.time, "perf_counter", count().__next__)
    disk.write(target, {"phones": []})
    assert disk.read(target) == {"phones": []}


def test_a_swap_always_refused_gives_up_after_100_tries_and_keeps_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "shelf.json"
    target.write_bytes(b"[]")
    tries: list[str] = []
    waits: list[float] = []

    def refused(source: str, destination: Path) -> None:
        tries.append(source)
        raise PermissionError(source)

    monkeypatch.setattr(os, "replace", refused)
    monkeypatch.setattr(disk.time, "sleep", waits.append)
    monkeypatch.setattr(disk.time, "perf_counter", count().__next__)
    with pytest.raises(PermissionError):
        disk.write(target, {"records": []})
    assert len(tries) == 100
    assert waits == [0.01] * 99
    assert target.read_bytes() == b"[]"
    assert [path.name for path in tmp_path.iterdir()] == ["shelf.json"]


def test_a_failed_fsync_goes_up_and_leaves_the_file_and_no_temporary_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "settings.json"
    target.write_bytes(b"{}")

    def failed(descriptor: int) -> None:
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(os, "fsync", failed)
    with pytest.raises(OSError, match="Input/output error"):
        disk.write(target, {"values": {}})
    assert target.read_bytes() == b"{}"
    assert [path.name for path in tmp_path.iterdir()] == ["settings.json"]
