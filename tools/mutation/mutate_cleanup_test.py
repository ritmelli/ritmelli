import ctypes
import os
import select
import signal
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock, call

import mutate
import pytest


def test_the_reaper_waits_for_each_child(monkeypatch: pytest.MonkeyPatch) -> None:
    system, worker, clock = Mock(), Mock(), Mock()
    monkeypatch.setattr(ctypes, "CDLL", system.load)
    monkeypatch.setattr(mutate, "Path", system.path)
    monkeypatch.setattr(mutate, "time", clock)
    monkeypatch.setattr(subprocess, "Popen", system.start)
    monkeypatch.setattr(select, "select", system.select)
    monkeypatch.setattr(mutate, "terminate", system.kill)
    monkeypatch.setattr(os, "waitpid", system.wait)
    system.start.return_value = worker
    prctl = system.load.return_value.prctl
    prctl.return_value = 0
    children = system.path.return_value.read_bytes
    children.side_effect = [b"12 34 ", *([b""] * 6)]
    failed = mutate.TEST_FAILED
    worker.poll.side_effect = [None, None, 0, failed, -signal.SIGTERM, None, None]
    system.select.side_effect = [([], [], []), *([([sys.stdin], [], [])] * 3)]
    worker.wait.return_value = -signal.SIGTERM
    clock.monotonic.side_effect = [5, 8.995]
    args = ["mutate.py", "--pytest", "8", "python", "-m", "pytest"]
    assert mutate.run(args) == 0
    system.load.assert_called_once_with(None)
    prctl.assert_called_once_with(36, 1, 0, 0, 0)
    system.path.assert_called_once_with("/proc/thread-self/children")
    assert 0 < mutate.TEST_FAILED < 256
    system.start.assert_called_once_with(
        [*mutate.SUPERVISOR, *args[3:]], stdin=subprocess.DEVNULL
    )
    assert system.select.call_args_list == [call([sys.stdin], [], [], 0.01)] * 2
    worker.terminate.assert_called_once_with()
    worker.wait.assert_called_once_with(timeout=4)
    assert system.kill.call_args_list == [call(12), call(34)]
    assert system.wait.call_args_list == [call(12, 1), call(34, 1)]
    clock.sleep.assert_called_once_with(pytest.approx(0.005))
    clock.monotonic = Mock(return_value=0)
    assert [mutate.run(args) for _ in range(3)] == [0, failed, 1]
    worker.wait.side_effect = [subprocess.TimeoutExpired("pytest", 4), TimeoutError]
    assert [mutate.run(args) for _ in range(2)] == [mutate.CLEANUP_TIMEOUT] * 2
    prctl.return_value = -1
    with pytest.raises(OSError, match="cannot adopt"):
        mutate.run(args)


def test_the_limit_on_a_stalled_reaper(monkeypatch: pytest.MonkeyPatch) -> None:
    process, clock = Mock(pid=123, returncode=mutate.TEST_FAILED), Mock()
    monkeypatch.setattr(mutate, "time", clock)
    monkeypatch.setattr(mutate, "terminate", kill := Mock())
    limit = mutate.TESTS_TIMEOUT
    clock.monotonic.side_effect = [5, 5 + limit]
    process.wait.side_effect = [subprocess.TimeoutExpired("pytest", limit), 0]
    with pytest.raises(subprocess.TimeoutExpired):
        mutate.finish(process, None)
    process.stdin.close.assert_called_once_with()
    kill.assert_called_once_with(-123)
    assert process.wait.call_args_list == [call(timeout=limit), call(timeout=0)]
    clock.monotonic = Mock(return_value=0)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(subprocess, "Popen", start := Mock(return_value=process))
    failed = mutate.TEST_FAILED
    process.wait.side_effect = [failed, failed, 0, 1, mutate.CLEANUP_TIMEOUT]
    assert mutate.failure(Path(), [Path("test.py")]) == b""
    args, options = start.call_args
    assert args[0][2:5] == [mutate.__file__, "--pytest", str(limit)]
    assert options["start_new_session"] and options["stdin"] == subprocess.PIPE
    assert options["creationflags"] == 0
    mutate.finish(process, None)
    with pytest.raises(RuntimeError, match="pytest supervision failed"):
        mutate.finish(process, None)
    with pytest.raises(subprocess.TimeoutExpired):
        mutate.finish(process, None)
    process.stdin = None
    with pytest.raises(AssertionError):
        mutate.finish(process, None)
