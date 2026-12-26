import sys
from pathlib import Path
from unittest.mock import Mock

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


def test_a_refused_file_is_unreadable_with_no_second_try(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    refused = Mock(side_effect=PermissionError(13, "Permission denied"))
    monkeypatch.setattr(Path, "read_bytes", refused)
    said = disk.Unreadable("[Errno 13] Permission denied")
    assert disk.read(tmp_path / "shelf.json") == said
    refused.assert_called_once_with()
