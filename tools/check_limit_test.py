import subprocess
import sys
import threading
from collections.abc import Iterable
from pathlib import Path
from types import SimpleNamespace

import check
import pytest

ENDED = ["terminate", check.KILL_TIMEOUT, "kill", "wait"]


def stalled(monkeypatch: pytest.MonkeyPatch, out: Iterable[object]) -> list[object]:
    done: list[object] = []

    class Stalled:
        pid = 4321
        returncode = None

        def __init__(self, command: list[str], **given: object) -> None:
            self.command = command
            self.stdout = out
            done.append(given.get("stderr"))

        def communicate(self, timeout: float) -> tuple[bytes, bytes]:
            done.append(timeout)
            raise subprocess.TimeoutExpired(self.command, timeout)

        def terminate(self) -> None:
            done.append("terminate")

        def kill(self) -> None:
            done.append("kill")

        def wait(self, timeout: float | None = None) -> None:
            done.append(timeout or "wait")
            if timeout:
                raise subprocess.TimeoutExpired(self.command, timeout)

    def run(command: list[str], **given: object) -> None:
        done.append((command, given))

    monkeypatch.setattr(subprocess, "Popen", Stalled)
    monkeypatch.setattr(subprocess, "run", run)
    return done


def test_a_step_past_its_limit_is_stopped_then_killed_with_its_children_on_windows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    done = stalled(monkeypatch, [])
    for platform in ("win32", "linux"):
        monkeypatch.setattr(sys, "platform", platform)
        with pytest.raises(subprocess.TimeoutExpired):
            check.ran(tmp_path, ["uv", "run", "pytest"])
    tree = ["taskkill", "/T", "/F", "/PID", "4321"]
    killed = (tree, {"capture_output": True, "timeout": 60.0})
    devnull = subprocess.DEVNULL
    assert done == [devnull, 900.0, killed, *ENDED, devnull, 900.0, *ENDED]


def test_a_step_that_prints_nothing_stops_at_its_limit_without_waiting_for_its_reader(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    held = threading.Event()
    done = stalled(monkeypatch, iter(held.wait, True))
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(check, "STEP_TIMEOUT", 0.2)
    before = set(threading.enumerate())
    with pytest.raises(subprocess.TimeoutExpired) as stopped:
        check.echoed(tmp_path, ["uv", "run", "pytest"])
    daemons = [thread.daemon for thread in set(threading.enumerate()) - before]
    seen = (stopped.value.timeout, [*done], daemons)
    held.set()
    assert seen == (0.2, [subprocess.STDOUT, *ENDED], [True])


def test_a_step_whose_output_cannot_be_written_is_ended_and_the_error_raised(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    done = stalled(monkeypatch, [b"collected 1 item\n"])
    monkeypatch.setattr(sys, "platform", "linux")

    def gone(_: bytes) -> None:
        raise BrokenPipeError

    closed = SimpleNamespace(buffer=SimpleNamespace(write=gone))
    monkeypatch.setattr(sys, "stdout", closed)
    with pytest.raises(BrokenPipeError):
        check.echoed(tmp_path, ["uv", "run", "pytest"])
    assert done == [subprocess.STDOUT, *ENDED]
