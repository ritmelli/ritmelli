import sys
from pathlib import Path

import pytest

from ritmelli.storage import disk


@pytest.mark.skipif(sys.platform != "win32", reason="the swap Windows refuses")
def test_a_file_held_open_the_whole_time_stays_and_the_write_gives_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "shelf.json"
    target.write_bytes(b"[]")
    monkeypatch.setattr(disk, "STEP", 0)
    with target.open("rb"), pytest.raises(PermissionError):
        disk.write(target, {"records": []})
    assert target.read_bytes() == b"[]"
    assert [path.name for path in tmp_path.iterdir()] == ["shelf.json"]


def test_a_file_held_for_99_tries_is_read_on_the_100th(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "settings.json"
    target.write_bytes(b"{}")
    waits: list[float] = []
    read = Path.read_bytes

    def held(path: Path) -> bytes:
        if len(waits) < 99:
            raise PermissionError(path)
        return read(path)

    monkeypatch.setattr(Path, "read_bytes", held)
    monkeypatch.setattr(disk.time, "sleep", waits.append)
    assert disk.read_bytes(target) == b"{}"
    assert waits == [0.01] * 99
