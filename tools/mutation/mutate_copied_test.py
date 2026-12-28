import ctypes
import os
import signal
import subprocess
import sys
from ctypes import Array, c_uint32
from pathlib import Path
from subprocess import TimeoutExpired
from typing import IO
from unittest.mock import Mock, call

import mutate
import pytest
from mutate_test import every_change

FILES = {
    ".gitignore": "filter/apo/saida/\nfilter/bench/out/\nbuild/\n",
    "filter/apo/saida/voz.dll": "built",
    "filter/bench/out/bench.dll": "built",
    "build/other.dll": "built",
}


def test_the_reaper_waits_for_each_child(monkeypatch: pytest.MonkeyPatch) -> None:
    system, worker, clock = Mock(), Mock(returncode=None), Mock()
    monkeypatch.setattr(ctypes, "CDLL", system.load)
    monkeypatch.setattr(mutate, "Path", system.path)
    monkeypatch.setattr(mutate, "time", clock)
    monkeypatch.setattr(subprocess, "Popen", run := Mock(return_value=worker))
    monkeypatch.setattr(mutate, "select", system)
    monkeypatch.setattr(signal, "signal", trap := Mock())
    monkeypatch.setattr(mutate, "terminate", system.kill)
    monkeypatch.setattr(os, "waitpid", system.wait)
    system.load.return_value.prctl.side_effect = [0] * 13 + [-1]
    system.path.return_value.read_bytes.side_effect = [b"12 34 ", *([b""] * 13)]
    failed, term, stop = mutate.TEST_FAILED, -signal.SIGTERM, 10
    monkeypatch.setattr(signal, "Signals", {"SIGUSR1": stop})
    late = TimeoutExpired("", 4)
    worker.wait.side_effect = [-stop, 0, -9, term, late, TimeoutError, -stop, -stop, 1]
    worker.poll.side_effect = [None] * 4 + [0, 2, None, term] + [None] * 16 + [failed]
    system.select.side_effect = [([], [], []), *([([sys.stdin], [], [])] * 11)]
    clock.monotonic.side_effect = [5, 8.995, *([0] * 12)]
    args = ["mutate.py", "--pytest", "8", "python", "-m", "pytest", "a test.py"]
    assert mutate.run(args) == mutate.TEST_TIMEOUT
    assert system.load.mock_calls == [call(None), call().prctl(36, 1, 0, 0, 0)]
    system.path.assert_called_with("/proc/thread-self/children")
    run.assert_called_with(args[3:], stdin=subprocess.DEVNULL, start_new_session=False)
    trap.assert_called_once_with(signal.SIGTERM, signal.default_int_handler)
    assert system.select.call_args_list == [call([sys.stdin], [], [], 0.01)] * 2
    worker.wait.assert_called_once_with(timeout=4)
    assert system.kill.call_args_list == [call(12), call(34)]
    assert system.wait.call_args_list == [call(12, 1), call(34, 1)]
    clock.sleep.assert_called_once_with(pytest.approx(0.005))
    assert [mutate.run(args) for _ in range(6)] == [0, failed, 1, 0, 1, 1]
    assert [mutate.run(args) for _ in range(2)] == [mutate.CLEANUP_TIMEOUT] * 2
    worker.send_signal.side_effect = lambda s=stop: setattr(worker, "returncode", -s)
    assert mutate.run(args) == 1
    args[1], worker.returncode = "--guard", None
    assert [mutate.run(args) for _ in range(3)] == [1, 1, failed]
    run.assert_called_with(args[3:], stdin=None, start_new_session=True)
    assert worker.send_signal.call_args_list == [call(stop)] * 7
    with pytest.raises(OSError, match="cannot adopt"):
        mutate.run(args)


def test_the_limit_on_failed_pytest_cleanup(monkeypatch: pytest.MonkeyPatch) -> None:
    process, limit = Mock(pid=123, returncode=mutate.TEST_FAILED), mutate.TESTS_TIMEOUT
    monkeypatch.setattr(mutate, "windows_job", Mock(return_value=None))
    with pytest.raises(OSError, match="Windows refused the job for pytest"):
        mutate.isolate(process)
    assert process.mock_calls == [call.kill(), call.wait(timeout=limit)]
    monkeypatch.setattr(mutate, "time", clock := Mock())
    monkeypatch.setattr(mutate, "terminate", kill := Mock())
    monkeypatch.setattr(mutate, "Path", path := Mock())
    path.return_value.read_bytes.return_value = b"456 "
    monkeypatch.setattr(os, "waitpid", reap := Mock(side_effect=ChildProcessError))
    clock.monotonic.side_effect = [5, 5 + limit, *([0] * 5)]
    process.communicate.side_effect = [late := TimeoutExpired("", limit), *([None] * 5)]
    with pytest.raises(TimeoutExpired):
        mutate.finish(process, None)
    process.communicate.assert_called_once_with(timeout=limit * 0.75)
    kill.assert_called_once_with(-123)
    path.assert_called_once_with("/proc/123/task/123/children")
    reap.assert_called_once_with(456, 1)
    assert process.wait.call_args_list == [call(timeout=limit), call(timeout=0)]
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(subprocess, "Popen", start := Mock(return_value=process))
    assert 0 < process.returncode < 256
    assert mutate.failure(Path(), [Path("test.py")]) == b""
    args, options = start.call_args
    runner, seconds = [sys.executable, "-B", mutate.__file__], str(limit)
    assert args[0][:10] == [*runner, "--guard", seconds, *runner, "--pytest", seconds]
    assert options["start_new_session"] and options["stdin"] == subprocess.PIPE
    assert options["creationflags"] == 0
    process.wait.side_effect, process.returncode = [late, late], 0
    assert mutate.failure(Path(), [Path("test.py")]) is None
    process.returncode = mutate.TEST_TIMEOUT
    assert mutate.failure(Path(), [Path("test.py")]) == b"the tests ran past 120 s\n"
    process.returncode = 1
    with pytest.raises(RuntimeError, match="pytest supervision failed"):
        mutate.finish(process, None)
    process.returncode = mutate.CLEANUP_TIMEOUT
    with pytest.raises(TimeoutExpired):
        mutate.finish(process, None)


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


@pytest.mark.timeout(10)
@pytest.mark.skipif(sys.platform != "linux", reason="Linux subreaper")
def test_only_pytest_descendants_are_reaped(tmp_path: Path) -> None:
    prctl = ctypes.CDLL(None).prctl
    before, after = ctypes.c_int(), ctypes.c_int()
    assert prctl(37, ctypes.byref(before), 0, 0, 0) == 0
    test, child = tmp_path / "values_test.py", tmp_path / "child"
    scenario = """import os, signal, subprocess
from pathlib import Path
def test_run():
    child = subprocess.Popen(["sleep", "30"], start_new_session=True)
    Path("child").write_text(str(child.pid))
    assert os.getpgrp() == os.getppid()
"""
    test.write_text(scenario, "utf-8")
    launcher = "exec 3<&0; cat <&3 & echo $!; while [ ! -e child ]; do sleep .01; done"
    cmd, pipe = ["sh", "-c", launcher], subprocess.PIPE
    try:
        assert prctl(36, 1, 0, 0, 0) == 0
        with subprocess.Popen(cmd, cwd=tmp_path, stdin=pipe, stdout=pipe) as earlier:
            assert earlier.stdout
            pid = int(earlier.stdout.readline())
            try:
                assert mutate.failure(tmp_path, [test]) is None
                assert not Path("/proc", child.read_text("utf-8")).exists()
                assert earlier.wait(timeout=2) == 0
                assert earlier.communicate(b"alive", timeout=2)[0] == b"alive"
                assert os.waitpid(pid, 0) == (pid, 0)
            finally:
                child.touch()
        assert prctl(37, ctypes.byref(after), 0, 0, 0) == 0 and after.value == 1
        assert prctl(36, 0, 0, 0, 0) == 0
        for target in ("os.getppid()", "0", "os.getpid()"):
            child.unlink()
            test.write_text(f"{scenario}    os.kill({target}, signal.SIGTERM)", "utf-8")
            with pytest.raises(RuntimeError, match="pytest supervision failed"):
                mutate.failure(tmp_path, [test])
            assert not Path("/proc", child.read_text("utf-8")).exists()
        assert prctl(37, ctypes.byref(after), 0, 0, 0) == 0 and after.value == 0
    finally:
        assert prctl(36, before.value, 0, 0, 0) == 0


def test_the_windows_job_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    steps, process, clock = Mock(), Mock(pid=321, returncode=1), Mock()
    job, limit = steps.job.return_value, mutate.TESTS_TIMEOUT
    active = iter([2, 1, 0, 0, 1, 0])

    def opened(command: list[str], stdout: IO[bytes], **options: int) -> object:
        assert options["creationflags"] == mutate.CREATE_SUSPENDED
        assert options["stdin"] is None and command[:3] == [sys.executable, "-B", "-m"]
        stdout.write(b"failed")
        return process

    def query(h: int, kind: int, counts: Array[c_uint32], size: int, out: None) -> int:
        assert (h, kind, len(counts), size, out) == (job.handle, 1, 12, 48, None)
        counts[10] = next(active)
        return 1

    monkeypatch.setattr(mutate, "time", clock)
    monkeypatch.setattr(subprocess, "Popen", opened)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(mutate, "windows_job", steps.job)
    monkeypatch.setattr(mutate, "let_run", steps.resume)
    load = Mock(return_value=Mock(QueryInformationJobObject=query))
    monkeypatch.setattr(ctypes, "WinDLL", load, raising=False)
    clock.monotonic.side_effect = [0, 0, 1, limit - 0.003, limit]
    assert mutate.failure(Path(), [Path("test.py")]) == b"failed"
    assert process.wait.call_args_list == [call(timeout=limit)] * 2
    assert steps.mock_calls == [call.job(321), call.resume(321), call.job().end()]
    load.assert_called_once_with("kernel32")

    def advance(timeout: float) -> None:
        clock.monotonic.return_value += timeout

    clock.monotonic = Mock(return_value=0)
    process.wait.side_effect = [TimeoutExpired("pytest", limit), 0]
    assert mutate.failure(Path(), [Path("test.py")]) == b"the tests ran past 120 s\n"
    process.wait.side_effect, job.end.side_effect = advance, lambda: advance(0.25)
    with pytest.raises(TimeoutError, match="cleanup exceeded its deadline"):
        mutate.finish(process, job)
    process.wait.assert_called_with(timeout=limit - 0.25)
    assert clock.sleep.call_args_list == [call(0.01), call(pytest.approx(0.003))]
    job.end.side_effect = lambda: advance(limit + 1)
    with pytest.raises(TimeoutError, match="cleanup exceeded its deadline"):
        mutate.finish(process, job)
    process.wait.assert_called_with(timeout=0)
    load.return_value.QueryInformationJobObject = Mock(return_value=0)
    monkeypatch.setattr(ctypes, "WinError", PermissionError, raising=False)
    with pytest.raises(PermissionError):
        mutate.finish(process, job)


@pytest.mark.timeout(10)
def test_syntax_error_shown(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    test = tmp_path / "planted syntax_test.py"
    test.write_text("import planted\n", "utf-8")
    failed = "planted.py: the tests the check runs for it fail with no change\n"
    assert every_change(tmp_path, "A =\n") == failed
    assert "SyntaxError" in capsys.readouterr().err
    test.unlink()
    with pytest.raises(SyntaxError):
        every_change(tmp_path, "A =\n")
