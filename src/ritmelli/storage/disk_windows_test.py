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
    monkeypatch.setattr(disk.time, "sleep", list[float]().append)
    with target.open("rb"), pytest.raises(PermissionError):
        disk.write(target, {"records": []})
    assert target.read_bytes() == b"[]"
    assert [path.name for path in tmp_path.iterdir()] == ["shelf.json"]
