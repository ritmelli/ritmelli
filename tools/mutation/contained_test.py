import ctypes
import os
import signal
import subprocess
import sys
from types import SimpleNamespace
from typing import Any
from unittest.mock import ANY, Mock, call

import contained
import pytest

COMMAND = ["python", "-m", "pytest"]
PIPES = {"stdin": subprocess.DEVNULL, "stdout": ANY}
SUSPENDED = call.Popen(COMMAND, **PIPES, creationflags=4)
ASKED = call.QueryInformationJobObject(88, 1, ANY, 48, None)
LEFT = {
    "linux": [
        call.prctl(36, 1),
        call.Popen(COMMAND, **PIPES),
        call.tests_run(),
        call.Path("/proc/thread-self/children"),
        call.children(),
        call.kill(7, 9),
        call.kill(8, 9),
        call.wait(),
        call.children(),
        call.kill(9, 9),
        call.wait(),
        call.children(),
        call.wait(),
    ],
    "win32": [
        SUSPENDED,
        call.windows_job(7),
        call.let_run(7),
        call.tests_run(),
        call.end(),
        ASKED,
        ASKED,
        ASKED,
    ],
}
REFUSED = {
    "linux": [call.prctl(36, 1)],
    "win32": [SUSPENDED, call.windows_job(7), call.kill_child()],
}


def system(platform: str, monkeypatch: pytest.MonkeyPatch, refuses: bool) -> Mock:
    fake = Mock()
    answers = [(0, 0), (1, 2), (1, 0)]

    def query(_handle: int, _kind: int, counts: Any, *_: object) -> int:
        answered, counts[10] = answers.pop(0)
        return answered

    job = SimpleNamespace(handle=88, end=fake.end)
    fake.prctl.return_value = -refuses
    fake.Popen.return_value = SimpleNamespace(pid=7, kill=fake.kill_child)
    fake.windows_job.return_value = None if refuses else job
    fake.QueryInformationJobObject.side_effect = query
    fake.Path.return_value = SimpleNamespace(read_bytes=fake.children)
    fake.children.side_effect = [b"7 8 ", b"9 ", b""]
    fake.wait.side_effect = [None, None, ChildProcessError]
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(ctypes, "CDLL", {None: fake}.__getitem__)
    monkeypatch.setattr(ctypes, "WinDLL", {"kernel32": fake}.get, raising=False)
    monkeypatch.setattr(signal, "SIGKILL", 9, raising=False)
    for module, names in {
        subprocess: ["Popen"],
        os: ["kill", "wait"],
        contained: ["Path", "windows_job", "let_run"],
    }.items():
        for name in names:
            named = getattr(fake, name)
            monkeypatch.setattr(module, name, named, raising=module is not os)
    return fake


@pytest.mark.parametrize("platform", LEFT)
def test_every_process_the_tests_left_is_killed_until_none_is_left(
    platform: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = system(platform, monkeypatch, refuses=False)
    with contained.contained(COMMAND):
        fake.tests_run()
    assert fake.mock_calls == LEFT[platform]


@pytest.mark.parametrize("platform", REFUSED)
def test_a_system_that_refuses_to_hold_the_tests_runs_none(
    platform: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = system(platform, monkeypatch, refuses=True)
    with pytest.raises(OSError, match="of the tests"), contained.contained(COMMAND):
        fake.tests_run()
    assert fake.mock_calls == REFUSED[platform]
