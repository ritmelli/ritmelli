import ctypes
import os
import signal
import subprocess
import sys
from ctypes import Array, c_uint32
from pathlib import Path
from typing import IO
from unittest.mock import ANY, Mock, call

import mutate
import pytest
from mutate_test import every_change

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
def test_stopping_during_launch_or_exit_reaps_each_generation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, at_launch: bool
) -> None:
    calls, process = Mock(), Mock(returncode=0)
    calls.load.return_value.prctl = prctl = Mock(return_value=0)
    monkeypatch.setattr(ctypes, "CDLL", calls.load)
    monkeypatch.setattr(os, "waitpid", calls.wait)
    monkeypatch.setattr(mutate, "terminate", calls.end)
    monkeypatch.setattr(mutate, "Path", path := Mock())
    path.return_value.read_bytes.side_effect = [b"3", b"3 318", b"3 819", b"3"]
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(mutate, "time", clock := Mock(monotonic=Mock(return_value=0)))

    def starting(command: list[str], **options: int) -> object:
        assert command[:4] == ["/bin/sh", "-c", '"$@" || exit 255', "pytest"]
        assert (options["start_new_session"], options["creationflags"]) == (True, 0)
        if at_launch:
            signal.raise_signal(signal.SIGINT)
        return process

    monkeypatch.setattr(subprocess, "Popen", starting)
    process.wait.return_value = -signal.SIGTERM if at_launch else 0
    if not at_launch:
        process.terminate.side_effect = lambda: signal.raise_signal(signal.SIGINT)
    with pytest.raises(KeyboardInterrupt):
        mutate.failure(tmp_path, [tmp_path / "test.py"])
    process.terminate.assert_called_once_with()
    limit = mutate.TESTS_TIMEOUT
    wait, stop = call(timeout=limit), call(timeout=limit / 2)
    assert process.wait.call_args_list == ([stop] if at_launch else [wait, stop])
    path.assert_called_with("/proc/thread-self/children")
    calls.load.assert_called_with(None)
    read = call(37, ANY, 0, 0, 0)
    assert ctypes.cast(prctl.call_args_list[0].args[1], ctypes.c_void_p).value
    assert prctl.call_args_list == [read, call(36, 1, 0, 0, 0), call(36, 0, 0, 0, 0)]
    assert calls.end.call_args_list == [call(318), call(819)]
    assert calls.wait.call_args_list == [call(318, 1), call(819, 1)]
    assert 0 < clock.sleep.call_args.args[0] < 1
    prctl.return_value = -1
    with pytest.raises(OSError, match="child adoption"), mutate.adopt():
        pytest.fail()


def test_a_stalled_supervisor_is_killed(monkeypatch: pytest.MonkeyPatch) -> None:
    limit = mutate.TESTS_TIMEOUT
    monkeypatch.setattr(mutate, "time", clock := Mock())
    monkeypatch.setattr(mutate, "terminate", kill := Mock())
    monkeypatch.setattr(mutate, "children", children := Mock(return_value=set()))
    monkeypatch.setattr(os, "waitpid", Mock())
    clock.monotonic.side_effect = [0, 0, limit / 2]
    process = Mock(pid=321)
    late = subprocess.TimeoutExpired("pytest", limit)
    process.wait.side_effect = [late, -9, 1, mutate.TEST_FAILED, 0]
    with pytest.raises(subprocess.TimeoutExpired):
        mutate.finish(process, set())
    kill.assert_called_once_with(-321)
    assert process.wait.call_args_list == [call(timeout=limit / 2)] * 2
    clock.monotonic = Mock(return_value=0)
    with pytest.raises(RuntimeError, match="pytest supervision failed"):
        mutate.finish(process, set())
    mutate.finish(process, set())
    children.return_value = {4}
    clock.monotonic.side_effect = [0, 0, limit]
    with pytest.raises(TimeoutError, match="still running"):
        mutate.finish(process, set())


def test_the_windows_job_holds_pytest_before_it_runs_and_reports_who_is_left(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    steps, process, clock = Mock(), Mock(pid=321, returncode=1), Mock()
    job = steps.job.return_value
    limit = mutate.TESTS_TIMEOUT

    def opened(command: list[str], stdout: IO[bytes], **options: int) -> object:
        assert options["creationflags"] == mutate.CREATE_SUSPENDED
        assert command[:3] == [sys.executable, "-B", "-m"]
        stdout.write(b"failed")
        return process

    def query(h: int, kind: int, counts: Array[c_uint32], size: int, out: None) -> int:
        assert (h, kind, len(counts), size, out) == (job.handle, 1, 12, 48, None)
        counts[10] = next(active)
        return 1

    active = iter([2, 0, 1, 0])
    monkeypatch.setattr(mutate, "time", clock)
    monkeypatch.setattr(subprocess, "Popen", opened)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(mutate, "windows_job", steps.job)
    monkeypatch.setattr(mutate, "let_run", steps.resume)
    monkeypatch.setattr(ctypes, "WinDLL", load := Mock(), raising=False)
    load.return_value.QueryInformationJobObject = query
    clock.monotonic.side_effect = [0, 0, limit - 0.003, limit]
    assert mutate.failure(tmp_path, [tmp_path / "test.py"]) == b"failed"
    assert process.wait.call_args_list == [call(timeout=limit)] * 2
    assert steps.mock_calls == [call.job(321), call.resume(321), call.job().end()]
    load.assert_called_once_with("kernel32")

    def advance(timeout: float) -> None:
        clock.monotonic.return_value += timeout

    clock.monotonic = Mock(return_value=0)
    process.wait.side_effect = advance
    job.end.side_effect = lambda: advance(0.25)
    with pytest.raises(TimeoutError, match="programs started by pytest"):
        mutate.finish(process, job)
    process.wait.assert_called_with(timeout=limit - 0.25)
    clock.sleep.assert_called_once_with(pytest.approx(0.003))
    job.end.side_effect = lambda: advance(limit + 1)
    with pytest.raises(TimeoutError):
        mutate.finish(process, job)
    process.wait.assert_called_with(timeout=0)
    load.return_value.QueryInformationJobObject = Mock(return_value=0)
    monkeypatch.setattr(ctypes, "WinError", PermissionError, raising=False)
    with pytest.raises(PermissionError):
        mutate.finish(process, job)


@pytest.mark.timeout(10)
def test_a_syntax_error_shows_what_its_tests_say_before_it_stops_the_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    test = tmp_path / "planted_test.py"
    test.write_text("import planted\n", "utf-8")
    failed = "planted.py: the tests the check runs for it fail with no change\n"
    assert every_change(tmp_path, "A =\n") == failed
    assert "SyntaxError" in capsys.readouterr().err
    test.unlink()
    with pytest.raises(SyntaxError):
        every_change(tmp_path, "A =\n")
