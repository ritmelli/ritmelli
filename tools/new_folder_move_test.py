import ctypes
import errno
import os
import re
import sys
from pathlib import Path
from unittest import mock

import pytest
from check_test import planted
from new_folder_move import moved

from ritmelli.transports.mock_test import link


def held() -> dict[str, tuple[int, int, bytes]]:
    found: dict[str, tuple[int, int, bytes]] = {}
    for path in Path().rglob("*"):
        stat = path.lstat()
        content = path.read_bytes() if path.is_file() else b""
        found[path.as_posix()] = (stat.st_ino, stat.st_mode, content)
    return found


def test_a_folder_goes_whole_to_a_new_place_and_never_over_what_is_already_there(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    planted(Path(), {"page/src/main.js": "start();", "full/theirs": "a", "file": "b"})
    Path("empty").mkdir(0o700)
    link(tmp_path / "link", tmp_path / "full")
    before = held()
    for there in ("empty", "full", "file", "link"):
        with pytest.raises(FileExistsError):
            moved(Path("page"), Path(there))
        assert held() == before
    moved(Path("page"), Path("new"))
    assert held() == {name.replace("page", "new"): was for name, was in before.items()}


def test_the_move_asks_linux_to_replace_nothing_and_a_refusal_is_an_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    libc = mock.Mock()
    libc.return_value.renameat2.side_effect = (0, -1)
    monkeypatch.setattr(ctypes, "CDLL", libc)
    monkeypatch.setattr(sys, "platform", "linux")
    moved(Path("page"), Path("new"))
    ctypes.set_errno(errno.EINVAL)
    told = f"[Errno {errno.EINVAL}] {os.strerror(errno.EINVAL)}: 'new'"
    with pytest.raises(OSError, match=f"^{re.escape(told)}$"):
        moved(Path("page"), Path("new"))
    asked = mock.call().renameat2(-100, b"page", -100, b"new", 1)
    assert libc.mock_calls == [mock.call(None, use_errno=True), asked] * 2
