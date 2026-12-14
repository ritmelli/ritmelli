import subprocess
import sys
import threading
from pathlib import Path

import check
import pytest


def stalled(monkeypatch: pytest.MonkeyPatch, held: threading.Event) -> list[object]:
    done: list[object] = []

    class Stalled:
        pid = 4321

        def __init__(self, command: list[str], **_: object) -> None:
            self.command = command
            self.stdout = iter(held.wait, True)

        def communicate(self, timeout: float) -> tuple[bytes, bytes]:
            done.append(timeout)
            raise subprocess.TimeoutExpired(self.command, timeout)

        def kill(self) -> None:
            done.append("kill")

        def wait(self) -> None:
            done.append("wait")

    def run(command: list[str], **given: object) -> None:
        done.append((command, given))

    monkeypatch.setattr(subprocess, "Popen", Stalled)
    monkeypatch.setattr(subprocess, "run", run)
    return done


def test_a_step_past_its_limit_is_killed_with_its_children_on_windows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    done = stalled(monkeypatch, threading.Event())
    for platform in ("win32", "linux"):
        monkeypatch.setattr(sys, "platform", platform)
        with pytest.raises(subprocess.TimeoutExpired):
            check.ran(tmp_path, ["uv", "run", "pytest"], subprocess.STDOUT)
    tree = ["taskkill", "/T", "/F", "/PID", "4321"]
    killed = (tree, {"capture_output": True, "timeout": 60.0})
    assert done == [900.0, killed, "kill", "wait", 900.0, "kill", "wait"]


def test_a_step_that_prints_nothing_stops_at_its_limit_without_waiting_for_its_reader(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    held = threading.Event()
    done = stalled(monkeypatch, held)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(check, "STEP_TIMEOUT", 0.2)
    before = set(threading.enumerate())
    with pytest.raises(subprocess.TimeoutExpired) as stopped:
        check.echoed(tmp_path, ["uv", "run", "pytest"])
    daemons = [thread.daemon for thread in set(threading.enumerate()) - before]
    held.set()
    assert (stopped.value.timeout, done, daemons) == (0.2, ["kill", "wait"], [True])
