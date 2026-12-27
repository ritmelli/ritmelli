import ctypes
import os
import signal
import subprocess
import sys
from ctypes import Array, c_uint32
from pathlib import Path
from typing import IO
from unittest import mock
from unittest.mock import call

import mutate
import pytest
from mutate_test import TOOL, every_change

FILES = {
    ".gitignore": "filter/apo/saida/\nfilter/bench/out/\nbuild/\n",
    "filter/apo/saida/voz.dll": "built",
    "filter/bench/out/bench.dll": "built",
    "build/other.dll": "built",
}


@pytest.mark.timeout(10)
def test_a_built_dll_goes_to_the_copy_and_another_ignored_file_does_not(
    tmp_path: Path,
) -> None:
    root, into = tmp_path / "root", tmp_path / "into"
    for path, text in FILES.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text, "utf-8")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    mutate.copied(root, into)
    found = [each for each in into.rglob("*") if each.is_file()]
    copies = [each.relative_to(into).as_posix() for each in found]
    built = ["filter/apo/saida/voz.dll", "filter/bench/out/bench.dll"]
    assert sorted(copies) == [".gitignore", *built]


@pytest.mark.parametrize("at_launch", [True, False])
def test_a_stop_during_launch_or_exit_ends_the_group_before_it_escapes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, at_launch: bool
) -> None:
    process = mock.Mock()
    limit = mutate.TESTS_TIMEOUT

    def starting(command: list[str], **options: int) -> object:
        assert command[:4] == [sys.executable, "-B", str(TOOL), "--pytest"]
        assert (options["start_new_session"], options["creationflags"]) == (True, 0)
        if at_launch:
            signal.raise_signal(signal.SIGINT)
        return process

    process.wait.return_value = -signal.SIGTERM
    if not at_launch:
        process.terminate.side_effect = lambda: signal.raise_signal(signal.SIGINT)
    monkeypatch.setattr(subprocess, "Popen", starting)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(ctypes, "CDLL", load := mock.Mock())
    load.return_value.prctl.return_value = 0
    monkeypatch.setattr(mutate, "time", clock := mock.Mock())
    clock.monotonic.return_value = 0
    monkeypatch.setattr(mutate, "children", children := mock.Mock(return_value=set()))
    with pytest.raises(KeyboardInterrupt):
        mutate.failure(tmp_path, [tmp_path / "test.py"])
    process.terminate.assert_called_once_with()
    wait, stop = call(timeout=limit), call(timeout=limit / 2)
    assert process.wait.call_args_list == ([stop] if at_launch else [wait, stop])
    if at_launch:
        for code in (0, mutate.TEST_FAILED):
            process.wait.return_value = code
            mutate.finish(process, set())
        process.wait.return_value = 1
        with pytest.raises(RuntimeError, match="pytest supervision failed"):
            mutate.finish(process, set())
    else:
        monkeypatch.setattr(mutate, "terminate", kill := mock.Mock())
        clock.monotonic.side_effect = [0, 0, limit / 2]
        late = subprocess.TimeoutExpired("pytest", limit)
        process = mock.Mock(pid=321, wait=mock.Mock(side_effect=[late, late, -9]))
        children.side_effect = [{3}, {3, 4}, {3}]
        monkeypatch.setattr(os, "waitpid", reap := mock.Mock())
        with pytest.raises(subprocess.TimeoutExpired):
            mutate.failure(tmp_path, [tmp_path / "test.py"])
        assert kill.call_args_list == [call(-321), call(4)]
        reap.assert_called_once_with(4, 1)
        assert process.wait.call_args_list == [wait, stop, stop]


def test_linux_reaps_each_generation_after_pytest_and_restores_child_adoption(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = mock.Mock()
    prctl = calls.load.return_value.prctl
    prctl.return_value = 0
    monkeypatch.setattr(ctypes, "CDLL", calls.load)
    monkeypatch.setattr(ctypes, "byref", calls.byref)
    monkeypatch.setattr(subprocess, "Popen", calls.open)
    reaper = mock.Mock()
    monkeypatch.setattr(os, "waitpid", reaper.wait)
    monkeypatch.setattr(mutate, "terminate", reaper.end)
    monkeypatch.setattr(mutate, "Path", path := mock.Mock())
    path.return_value.read_text.side_effect = ["3", "3 318", "3 819", "3"]
    args = ["--pytest", "test"]
    calls.open.return_value.wait.side_effect = [-9, 0]
    assert ctypes.c_ubyte(mutate.run(args)).value == mutate.TEST_FAILED
    calls.open.assert_called_once_with(["test"])
    assert mutate.run(args) == 0
    process = mock.Mock()
    process.wait.return_value = 0
    with mutate.adopt() as prior:
        mutate.finish(process, prior)
    path.return_value.read_text.assert_called_with("utf-8")
    path.assert_called_with("/proc/thread-self/children")
    calls.load.assert_called_once_with(None)
    assert prctl.call_args_list == [
        call(37, calls.byref.return_value, 0, 0, 0),
        call(36, 1, 0, 0, 0),
        call(36, 0, 0, 0, 0),
    ]
    assert reaper.mock_calls == [
        item for p in (318, 819) for item in (call.end(p), call.wait(p, 1))
    ]
    path.return_value.read_text.side_effect = ["", "318", "318"]
    monkeypatch.setattr(mutate, "time", clock := mock.Mock())
    clock.monotonic.side_effect = [0, 0, mutate.TESTS_TIMEOUT]
    with pytest.raises(TimeoutError, match="still running"), mutate.adopt() as prior:
        mutate.finish(process, prior)
    clock.sleep.assert_not_called()
    prctl.side_effect = [0, -1]
    with pytest.raises(OSError, match="child adoption"), mutate.adopt():
        pytest.fail()


def check_windows_deadline(
    process: mock.Mock, job: mock.Mock, clock: mock.Mock, active: mock.Mock
) -> None:
    limit = mutate.TESTS_TIMEOUT

    def advance(timeout: float) -> None:
        clock.monotonic.return_value += timeout

    def just_before(timeout: float) -> None:
        advance(timeout - 0.003)

    def oversleep(seconds: float) -> None:
        advance(seconds + 0.004)

    clock.sleep.reset_mock()
    clock.sleep.side_effect = AssertionError("slept past the cleanup deadline")
    job.end.side_effect = lambda: advance(0.01)
    process.wait.side_effect = advance
    active.reset_mock()
    active.side_effect = [1]
    with pytest.raises(TimeoutError, match="programs started by pytest"):
        mutate.finish(process, job)
    active.assert_called_once_with()
    process.wait.assert_called_with(timeout=limit - 0.01)
    clock.sleep.assert_not_called()

    job.end.side_effect = lambda: advance(limit)
    active.side_effect = [0]
    mutate.finish(process, job)
    process.wait.assert_called_with(timeout=0)

    clock.sleep.side_effect = advance
    job.end.side_effect = None
    process.wait.side_effect = just_before
    active.side_effect = [1, 0]
    mutate.finish(process, job)
    clock.sleep.assert_called_once_with(pytest.approx(0.003))
    clock.sleep.side_effect = oversleep
    active.side_effect = [1, 0]
    with pytest.raises(TimeoutError, match="programs started by pytest"):
        mutate.finish(process, job)


def test_the_windows_job_holds_pytest_before_it_runs_and_reports_who_is_left(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    steps, process = mock.Mock(), mock.Mock(pid=321, returncode=1)
    job = steps.job.return_value
    job.handle = 123

    def opened(command: list[str], stdout: IO[bytes], **options: int) -> object:
        assert options["creationflags"] == mutate.CREATE_SUSPENDED
        assert command[:3] == [sys.executable, "-B", "-m"]
        stdout.write(b"failed")
        return process

    def query(h: int, kind: int, counts: Array[c_uint32], size: int, out: None) -> int:
        assert (h, kind, len(counts), size, out) == (123, 1, 12, 48, None)
        counts[10] = active()
        return 1

    load, clock = mock.Mock(), mock.Mock()
    query_job = load.return_value.QueryInformationJobObject
    query_job.side_effect = query
    active = mock.Mock(side_effect=[2, 0])
    clock.monotonic.return_value = 0
    monkeypatch.setattr(mutate, "time", clock)
    monkeypatch.setattr(subprocess, "Popen", opened)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(mutate, "windows_job", steps.job)
    monkeypatch.setattr(mutate, "let_run", steps.resume)
    monkeypatch.setattr(ctypes, "WinDLL", load, raising=False)
    assert mutate.failure(tmp_path, [tmp_path / "test.py"]) == b"failed"
    assert process.wait.call_args_list == [call(timeout=mutate.TESTS_TIMEOUT)] * 2
    assert steps.mock_calls == [call.job(321), call.resume(321), call.job().end()]
    load.assert_called_once_with("kernel32")

    [pause] = clock.sleep.call_args_list
    assert 0 < pause.args[0] < 1
    check_windows_deadline(process, job, clock, active)
    query_job.side_effect = None
    query_job.return_value = 0
    error = OSError("job query failed")
    monkeypatch.setattr(ctypes, "WinError", lambda: error, raising=False)
    with pytest.raises(OSError) as failed:
        mutate.finish(process, job)
    assert failed.value is error


@pytest.mark.timeout(10)
def test_a_syntax_error_shows_what_its_tests_say_before_it_stops_the_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "planted_test.py").touch()
    (tmp_path / "conftest.py").write_text("import planted\n", "utf-8")
    assert every_change(tmp_path, "A =\n") == (
        "planted.py: the tests the check runs for it fail with no change\n"
    )
    assert "SyntaxError" in capsys.readouterr().err
    config = tmp_path / "pytest.ini"
    config.write_text("[pytest]\npython_files = *_measure.py\n", "utf-8")
    with pytest.raises(SyntaxError):
        mutate.survivors(tmp_path, "planted.py", {1}, set())
