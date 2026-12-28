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
    system, worker, clock = Mock(), Mock(), Mock()
    monkeypatch.setattr(ctypes, "CDLL", system.load)
    monkeypatch.setattr(mutate, "Path", system.path)
    monkeypatch.setattr(mutate, "time", clock)
    monkeypatch.setattr(subprocess, "Popen", start := Mock(return_value=worker))
    monkeypatch.setattr(mutate, "select", system)
    monkeypatch.setattr(signal, "signal", trap := Mock())
    monkeypatch.setattr(mutate, "terminate", system.kill)
    monkeypatch.setattr(os, "waitpid", system.wait)
    prctl = system.load.return_value.prctl
    prctl.return_value = 0
    system.path.return_value.read_bytes.side_effect = [b"12 34 ", *([b""] * 8)]
    failed, term = mutate.TEST_FAILED, -signal.SIGTERM
    worker.poll.side_effect = [None, None, 0, failed, term, None, -9, None, None]
    system.select.side_effect = [([], [], []), *([([sys.stdin], [], [])] * 4)]
    worker.wait.side_effect = [term, -9, TimeoutExpired("pytest", 4), TimeoutError]
    clock.monotonic.side_effect = [5, 8.995]
    args = ["mutate.py", "--pytest", "8", "python", "-m", "pytest", "a test.py"]
    assert mutate.run(args) == 0
    system.load.assert_called_once_with(None)
    prctl.assert_called_once_with(36, 1, 0, 0, 0)
    system.path.assert_called_once_with("/proc/thread-self/children")
    assert 0 < failed < 256
    shell = ["/bin/sh", "-c", f'"$@" || exit {failed}', "pytest"]
    start.assert_called_once_with([*shell, *args[3:]], stdin=subprocess.DEVNULL)
    assert system.select.call_args_list == [call([sys.stdin], [], [], 0.01)] * 2
    worker.terminate.assert_called_once_with()
    worker.wait.assert_called_once_with(timeout=4)
    assert system.kill.call_args_list == [call(12), call(34)]
    assert system.wait.call_args_list == [call(12, 1), call(34, 1)]
    clock.sleep.assert_called_once_with(pytest.approx(0.005))
    clock.monotonic = Mock(return_value=0)
    assert [mutate.run(args) for _ in range(4)] == [0, failed, 1, 1]
    assert [mutate.run(args) for _ in range(2)] == [mutate.CLEANUP_TIMEOUT] * 2
    worker.poll.side_effect = lambda: trap.call_args.args[1](signal.SIGTERM, None)
    assert mutate.run(args) == 1
    prctl.return_value = -1
    with pytest.raises(OSError, match="cannot adopt"):
        mutate.run(args)


def test_the_limit_on_a_stalled_reaper(monkeypatch: pytest.MonkeyPatch) -> None:
    process, clock = Mock(pid=123, returncode=mutate.TEST_FAILED), Mock()
    monkeypatch.setattr(mutate, "time", clock)
    monkeypatch.setattr(mutate, "terminate", kill := Mock())
    limit = mutate.TESTS_TIMEOUT
    clock.monotonic.side_effect = [5, 5 + limit]
    process.wait.side_effect = [TimeoutExpired("pytest", limit), 0]
    with pytest.raises(TimeoutExpired):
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
    with pytest.raises(TimeoutExpired):
        mutate.finish(process, None)
    process.stdin = None
    with pytest.raises(AssertionError):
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
def test_only_pytest_descendants_are_reaped(tmp_path: Path) -> None:
    if sys.platform != "linux":
        pytest.skip("Linux subreaper")
    prctl = ctypes.CDLL(None).prctl
    before, after = ctypes.c_int(), ctypes.c_int()
    assert prctl(37, ctypes.byref(before), 0, 0, 0) == 0
    test = tmp_path / "values_test.py"
    scenario = f"""import os, signal, subprocess
from pathlib import Path
def test_run():
    Path("done").touch()
    child = subprocess.Popen(["sleep", "30"], start_new_session=True)
    Path("child").write_text(str(child.pid))
    if Path("group").exists():
        assert os.getpgrp() != {os.getpgrp()}
        os.killpg(os.getpgrp(), signal.SIGTERM)
    elif Path("stop").exists():
        os.kill(os.getppid(), signal.SIGTERM)
"""
    test.write_text(scenario, "utf-8")
    child = tmp_path / "child"
    launcher = "exec 3<&0; cat <&3 & echo $!; while [ ! -e done ]; do sleep .01; done"
    pipe = subprocess.PIPE
    try:
        assert prctl(36, 1, 0, 0, 0) == 0
        with subprocess.Popen(
            ["sh", "-c", launcher], cwd=tmp_path, stdin=pipe, stdout=pipe
        ) as earlier:
            assert earlier.stdout
            pid = int(earlier.stdout.readline())
            try:
                assert mutate.failure(tmp_path, [test]) is None
                assert not Path("/proc", child.read_text("utf-8")).exists()
                assert earlier.wait(timeout=2) == 0
                assert earlier.communicate(b"alive", timeout=2)[0] == b"alive"
                assert os.waitpid(pid, 0) == (pid, 0)
            finally:
                (tmp_path / "done").touch()
        assert prctl(37, ctypes.byref(after), 0, 0, 0) == 0 and after.value == 1
        assert prctl(36, 0, 0, 0, 0) == 0
        for target in ("stop", "group"):
            child.unlink()
            (tmp_path / target).touch()
            with pytest.raises(RuntimeError, match="pytest supervision failed"):
                mutate.failure(tmp_path, [test])
            assert not Path("/proc", child.read_text("utf-8")).exists()
        assert prctl(37, ctypes.byref(after), 0, 0, 0) == 0 and after.value == 0
    finally:
        assert prctl(36, before.value, 0, 0, 0) == 0


def test_the_windows_job_holds_pytest_before_it_runs_and_reports_who_is_left(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    steps, process, clock = Mock(), Mock(pid=321, returncode=1), Mock()
    job = steps.job.return_value
    limit = mutate.TESTS_TIMEOUT

    def opened(command: list[str], stdout: IO[bytes], **options: int) -> object:
        assert (options["creationflags"], options["stdin"]) == (
            mutate.CREATE_SUSPENDED,
            None,
        )
        assert command[:3] == [sys.executable, "-B", "-m"]
        stdout.write(b"failed")
        return process

    def query(h: int, kind: int, counts: Array[c_uint32], size: int, out: None) -> int:
        assert (h, kind, len(counts), size, out) == (job.handle, 1, 12, 48, None)
        counts[10] = next(active)
        return 1

    active = iter([2, 1, 0, 1, 0])
    monkeypatch.setattr(mutate, "time", clock)
    monkeypatch.setattr(subprocess, "Popen", opened)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(mutate, "windows_job", steps.job)
    monkeypatch.setattr(mutate, "let_run", steps.resume)
    monkeypatch.setattr(ctypes, "WinDLL", load := Mock(), raising=False)
    load.return_value.QueryInformationJobObject = query
    clock.monotonic.side_effect = [0, 0, 1, limit - 0.003, limit]
    assert mutate.failure(tmp_path, [tmp_path / "test.py"]) == b"failed"
    assert process.wait.call_args_list == [call(timeout=limit)] * 2
    assert steps.mock_calls == [call.job(321), call.resume(321), call.job().end()]
    load.assert_called_once_with("kernel32")

    def advance(timeout: float) -> None:
        clock.monotonic.return_value += timeout

    clock.monotonic = Mock(return_value=0)
    process.wait.side_effect = advance
    job.end.side_effect = lambda: advance(0.25)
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
def test_a_syntax_error_shows_what_its_tests_say_before_it_stops_the_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    test = tmp_path / "planted syntax_test.py"
    test.write_text("import planted\n", "utf-8")
    failed = "planted.py: the tests the check runs for it fail with no change\n"
    assert every_change(tmp_path, "A =\n") == failed
    assert "SyntaxError" in capsys.readouterr().err
    test.unlink()
    with pytest.raises(SyntaxError):
        every_change(tmp_path, "A =\n")
