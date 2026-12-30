import ctypes
import os
import signal
import subprocess
import sys
from typing import Any
from unittest.mock import ANY, Mock, call

import contained
import mutate
import pytest

COMMAND = ["python", "-m", "pytest"]
PIPES = {"stdin": subprocess.DEVNULL, "stdout": ANY}
SUSPENDED = call.Popen(COMMAND, **PIPES, creationflags=4)
CHILDREN = [call.Path("/proc/thread-self/children"), call.read_bytes()]
ASKED = call.QueryInformationJobObject(88, 1, ANY, 48, None)
EXIT_CODES = {"linux": [None, None, None], "win32": [None, 1, 1]}
LEFT = {
    "linux": [
        call.prctl(36, 1),
        call.Popen(COMMAND, **PIPES),
        *CHILDREN,
        call.waitpid(8, 1),
        call.sleep(0.02),
        *CHILDREN,
        call.kill(7, 9),
        call.kill(9, 9),
        call.wait(),
        *CHILDREN,
        call.kill(9, 9),
        call.wait(),
        *CHILDREN,
        call.wait(),
    ],
    "win32": [
        SUSPENDED,
        call.windows_job(7),
        call.let_run(7),
        call.sleep(0.02),
        call.end(),
        *[ASKED] * 3,
    ],
}
REFUSED = {
    "linux": [call.prctl(36, 1)],
    "win32": [SUSPENDED, call.windows_job(7), call.kill()],
}
OPEN = "import subprocess, sys; print(subprocess.Popen([sys.executable, '-c', '']).pid)"
WAITS_FOR_AN_ORPHAN = f"""import os, subprocess, sys
orphan = int(subprocess.check_output([sys.executable, "-c", {OPEN!r}]))
while os.path.exists(f"/proc/{{orphan}}"):
    pass
"""


def system(platform: str, monkeypatch: pytest.MonkeyPatch, refuses: bool) -> Mock:
    fake = Mock(pid=7, handle=88)
    answers = [(0, 0), (1, 2), (1, 0)]

    def query(_handle: int, _kind: int, counts: Any, *_: object) -> int:
        answered, counts[10] = answers.pop(0)
        return answered

    fake.prctl.return_value = -refuses
    fake.Popen.return_value = fake.Path.return_value = fake
    fake.poll = iter(EXIT_CODES[platform]).__next__
    fake.monotonic = iter([0, 4, 5]).__next__
    fake.windows_job.return_value = None if refuses else fake
    fake.QueryInformationJobObject.side_effect = query
    fake.read_bytes.side_effect = [b"7 8 ", b"7 9 ", b"9 ", b""]
    fake.wait.side_effect = [None, None, ChildProcessError]
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(ctypes, "CDLL", {None: fake}.__getitem__)
    monkeypatch.setattr(ctypes, "WinDLL", {"kernel32": fake}.get, raising=False)
    monkeypatch.setattr(contained, "time", fake)
    monkeypatch.setattr(signal, "SIGKILL", 9, raising=False)
    monkeypatch.setattr(os, "WNOHANG", 1, raising=False)
    for module, names in {
        subprocess: ["Popen"],
        os: ["kill", "wait", "waitpid"],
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
    with contained.contained(COMMAND) as child:
        assert contained.exit_code(child, 5) == EXIT_CODES[platform][-1]
    assert fake.mock_calls == LEFT[platform]


@pytest.mark.parametrize("platform", REFUSED)
def test_a_system_that_refuses_to_hold_the_tests_runs_none(
    platform: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = system(platform, monkeypatch, refuses=True)
    with pytest.raises(OSError, match="of the tests"), contained.contained(COMMAND):
        fake.tests_run()
    assert fake.mock_calls == REFUSED[platform]


@pytest.mark.timeout(10)
def test_an_orphan_that_ends_is_gone_while_the_tests_run() -> None:
    tests = [sys.executable, "-c", WAITS_FOR_AN_ORPHAN]
    command = [sys.executable, contained.__file__, "5", *tests]
    done = subprocess.run(command, stdin=mutate.HELD, stdout=subprocess.PIPE)
    assert done.stdout.split() == [b"0"]
