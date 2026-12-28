import contextlib
import ctypes
import os
import subprocess
import sys
from ctypes import Array, c_uint32
from pathlib import Path
from struct import calcsize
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


def test_pytest_supervision(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    system, worker, report = Mock(), Mock(), tmp_path / "result.xml"
    for key in "ctypes Path time select terminate os signal print".split():
        monkeypatch.setattr(mutate, key, getattr(system, key), raising=key != "print")
    monkeypatch.setattr(subprocess, "Popen", run := Mock(return_value=worker))
    libc = system.ctypes.CDLL.return_value
    libc.prctl.side_effect = [0] * 19 + [-1]
    libc.setsid.side_effect = [system.os.getpid()] * 15 + [-1]
    system.Path.return_value.read_bytes.side_effect = [b"timeout", b"1 2"] + [b""] * 20
    sig, term, usr, late = system.signal, -15, -10, TimeoutExpired("", 4)
    sig.SIGTERM, sig.Signals = -term, {"SIGUSR1": -usr}
    fail, exits = mutate.TEST_FAILED, [0] * 2 + [1] * 6 + [2, 2, term, term, None, 0]
    worker.poll.side_effect = [None] * 3 + exits + [None] * 18
    worker.wait.side_effect = [usr, usr, 0, -9, term, late, TimeoutError, 1, usr, fail]
    wake, check = system.select.select, call([sys.stdin], [], [], 0.01)
    first = [(0,), (0,), (1,), (1,)] + [(0,)] * 6
    wake.side_effect = first + [(0,), (1,)] * 7 + [(1,)] * 3
    system.time.monotonic.side_effect = [5, 8.995] + [0] * 18
    args = ["mutate.py", "--pytest", "8", "python", "--junitxml", str(report)]
    assert mutate.run(args) == mutate.TEST_TIMEOUT
    system.print.assert_called_once_with(system.os.getpid(), flush=True)
    assert system.ctypes.CDLL.mock_calls == [
        call(None),
        call().prctl(36, 1, 0, 0, 0),
        call().setsid(),
    ]
    assert system.Path.call_args_list == [
        call(str(report)),
        call("/proc/thread-self/children"),
        call("/proc/thread-self/children"),
    ]
    run.assert_called_once_with(args[3:], stdout=sys.stderr)
    sig.signal.assert_called_once_with(sig.SIGTERM, sig.default_int_handler)
    assert wake.call_args_list == [call([sys.stdin], [], [], 0), check, check]
    worker.wait.assert_called_once_with(timeout=4)
    assert system.terminate.call_args_list == [call(1), call(2)]
    assert system.os.waitpid.call_args_list == [call(1, 1), call(2, 1)]
    system.time.sleep.assert_called_once_with(pytest.approx(0.005))
    assert mutate.run(args) == 1 and run.call_count == 1
    assert mutate.run(args) == 0
    for tag, result in (("passed", 1), ("error", fail), ("failure", fail)):
        report.write_bytes(f"<testcase><{tag}/></testcase>".encode())
        assert mutate.run(args) == result
    assert [mutate.run(args) for _ in range(7)] == [1, 1, 0, 1, 0, 1, 1]
    assert [mutate.run(args) for _ in range(2)] == [mutate.CLEANUP_TIMEOUT] * 2
    assert [mutate.run(["", "--guard", *args[2:]]) for _ in range(3)] == [1, 1, fail]
    run.assert_called_with(args[3:])
    assert worker.send_signal.call_args_list == [call(-usr)] * 7
    assert mutate.run(args) == 1
    with pytest.raises(OSError, match="cannot adopt"):
        mutate.run(args)


def test_the_limit_on_failed_pytest_cleanup(monkeypatch: pytest.MonkeyPatch) -> None:
    process = Mock(pid=123, returncode=-9)
    monkeypatch.setattr(mutate, "time", clock := Mock())
    monkeypatch.setattr(mutate, "os", system := Mock())
    monkeypatch.setattr(mutate, "signal", Mock(Signals={"SIGCONT": 18}))
    system.waitpid.side_effect = [(0, 0), ChildProcessError, (789, 0)]
    system.kill.side_effect = [None, ProcessLookupError, None]
    clock.monotonic.side_effect = [0] + [(limit := mutate.TESTS_TIMEOUT) - 0.5] * 12
    late, exchange = TimeoutExpired("", limit), process.communicate
    exchange.side_effect = [late] + [(b"456",)] * 5 + [(b"789",), (b"",)]
    with pytest.raises(TimeoutExpired):
        mutate.finish(process, None)
    assert exchange.call_args_list == [call(timeout=limit * 0.75), call(timeout=0.5)]
    process.kill.assert_called_once_with()
    system.kill.assert_called_once_with(-123, 18)
    clock.sleep.assert_called_once_with(0.01)
    process.returncode, test = mutate.TEST_FAILED, [Path("test.py")]
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(subprocess, "Popen", start := Mock(return_value=process))
    assert 0 < process.returncode < 256 and mutate.failure(Path(), test) == b""
    (args,), options = start.call_args
    runner, seconds = [sys.executable, "-B", mutate.__file__], str(limit)
    assert args[:10] == [*runner, "--guard", seconds, *runner, "--pytest", seconds]
    assert options["stdin"] == options["stdout"] == subprocess.PIPE
    assert options["start_new_session"] and options["creationflags"] == 0
    assert args[12:15] == ["-c", mutate.PYTEST, "-x"]
    assert args[-5:-1] == [
        "-o",
        "junit_family=legacy",
        "--continue-on-collection-errors",
        "--junitxml",
    ]
    assert options["stderr"].closed and not Path(args[-1]).exists()
    process.wait.side_effect, process.returncode = [late, late], 0
    assert mutate.failure(Path(), test) is None
    process.returncode = mutate.TEST_TIMEOUT
    assert mutate.failure(Path(), test) == b"the tests ran past %d s\n" % limit
    killed = (-9, RuntimeError)
    for code, error in ((mutate.CLEANUP_TIMEOUT, TimeoutExpired), killed, killed):
        process.returncode = code
        with pytest.raises(error, match="pytest"):
            mutate.finish(process, None)
    assert system.waitpid.call_args_list == [call(456, 1), call(456, 1), call(789, 1)]
    for pid in (None, b"456"):
        exchange.side_effect = [TimeoutExpired("", limit, output=pid), (b"",)]
        with pytest.raises(TimeoutExpired):
            mutate.finish(process, None)
    assert system.kill.call_args_list == [call(-123, 18)] * 2 + [call(456, 18)]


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
def test_only_pytest_descendants_are_reaped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    prctl, before, after = ctypes.CDLL(None).prctl, ctypes.c_int(), ctypes.c_int()
    assert prctl(37, ctypes.byref(before), 0, 0, 0) == 0
    test, child = tmp_path / "values_test.py", tmp_path / "child"
    scenario = """import os, pathlib, signal, subprocess
def test_run():
    pathlib.Path("child").write_text(str(subprocess.Popen(["sleep", "30"], start_new_session=True).pid))
    assert os.getpgrp() == os.getppid()"""
    test.write_text(scenario, "utf-8")
    launcher = "exec 3<&0; cat <&3 & echo $!; while [ ! -e child ]; do sleep .01; done"
    cmd, pipe = ["timeout", "5", "sh", "-c", launcher], subprocess.PIPE
    try:
        assert prctl(36, 1, 0, 0, 0) == 0
        with subprocess.Popen(cmd, cwd=tmp_path, stdin=pipe, stdout=pipe) as earlier:
            assert mutate.failure(tmp_path, [test]) is None
            assert not Path("/proc", child.read_text("utf-8")).exists()
            assert earlier.wait(timeout=2) == 0
            pid, reply = earlier.communicate(b"alive", timeout=2)[0].split()
            assert reply == b"alive" and os.waitpid(int(pid), 0)[1] == 0
        stopped_group(tmp_path, test, monkeypatch)
        assert prctl(37, ctypes.byref(after), 0, 0, 0) == 0 and after.value == 1
        assert prctl(36, 0, 0, 0, 0) == 0
        for who in ("os.getppid()", "0", "os.getpid()"):
            child.unlink()
            test.write_text(f"{scenario}\n    os.kill({who}, signal.SIGTERM)", "utf-8")
            with pytest.raises(RuntimeError, match="pytest supervision failed"):
                mutate.failure(tmp_path, [test])
            assert not Path("/proc", child.read_text("utf-8")).exists()
        assert prctl(37, ctypes.byref(after), 0, 0, 0) == 0 and after.value == 0
    finally:
        assert prctl(36, before.value, 0, 0, 0) == 0
        assert prctl(37, ctypes.byref(after), 0, 0, 0) == 0
        assert after.value == before.value


def stopped_group(tmp_path: Path, test: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    hook = """import os, signal, subprocess, sys
from pathlib import Path
if sys.argv[1:2] == ["--pytest"] and os.getpgrp() == os.getppid():
    child = subprocess.Popen(["sleep", "30"], start_new_session=True, stdout=subprocess.DEVNULL)
    Path("pids").write_text(f"{os.getpid()} {child.pid}")
    os.killpg(os.getpgrp(), signal.SIGSTOP)"""
    (tmp_path / "sitecustomize.py").write_text(hook, "utf-8")
    pids = tmp_path / "pids"
    try:
        with (
            monkeypatch.context() as patch,
            pytest.raises(TimeoutExpired, match="pytest cleanup"),
        ):
            patch.setenv("PYTHONPATH", str(tmp_path))
            patch.setattr(mutate, "TESTS_TIMEOUT", 2)
            mutate.failure(tmp_path, [test])
        reaper, helper = pids.read_text("utf-8").split()
        assert not Path("/proc", reaper).exists()
        assert not Path("/proc", helper).exists()
    finally:
        if pids.exists():
            for pid in map(int, pids.read_bytes().split()):
                with contextlib.suppress(ChildProcessError):
                    if os.waitpid(pid, 1) == (0, 0):
                        mutate.terminate(pid)
                        os.waitpid(pid, 0)


def test_the_windows_job_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    steps, process, left = Mock(), Mock(pid=321, returncode=1), iter([2, 1, 0, 0, 1, 0])
    job, limit, test = steps.job.return_value, mutate.TESTS_TIMEOUT, [Path("test.py")]

    def opened(command: list[str], stdout: IO[bytes], **options: int) -> object:
        assert options["creationflags"] == mutate.CREATE_SUSPENDED
        assert options["stdin"] is None and command[:3] == [sys.executable, "-B", "-m"]
        stdout.write(b"failed")
        return process

    def query(h: int, kind: int, counts: Array[c_uint32], size: int, out: None) -> int:
        assert (h, kind, size, out) == (job.handle, 1, calcsize("4q4I"), None)
        counts[10] = next(left)
        return 1

    monkeypatch.setattr(mutate, "time", clock := Mock())
    monkeypatch.setattr(subprocess, "Popen", opened)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(mutate.tempfile, "NamedTemporaryFile", pytest.fail)
    monkeypatch.setattr(mutate, "windows_job", steps.job)
    monkeypatch.setattr(mutate, "let_run", steps.resume)
    load = Mock(return_value=Mock(QueryInformationJobObject=query))
    monkeypatch.setattr(ctypes, "WinDLL", load, raising=False)
    clock.monotonic.side_effect = [0, 0, 1, limit - 0.003, limit]
    assert mutate.failure(Path(), test) == b"failed"
    assert process.wait.call_args_list == [call(timeout=limit)] * 2
    assert steps.mock_calls == [call.job(321), call.resume(321), call.job().end()]
    load.assert_called_once_with("kernel32")
    durations: list[float] = []
    clock.monotonic = lambda: sum(durations)
    process.wait.side_effect = [TimeoutExpired("pytest", limit), 0]
    assert mutate.failure(Path(), test) == b"the tests ran past %d s\n" % limit
    process.wait.side_effect = lambda timeout=0.0: durations.append(timeout)
    for elapsed in (0.25, limit + 1):
        job.end.side_effect = lambda cost=elapsed: durations.append(cost)
        with pytest.raises(TimeoutError, match="cleanup exceeded its deadline"):
            mutate.finish(process, job)
        process.wait.assert_called_with(timeout=max(0, limit - elapsed))
    assert clock.sleep.call_args_list == [call(0.01), call(pytest.approx(0.003))]
    load.return_value.QueryInformationJobObject = Mock(return_value=0)
    monkeypatch.setattr(ctypes, "WinError", PermissionError, raising=False)
    with pytest.raises(PermissionError):
        mutate.finish(process, job)
    steps.job.return_value = None
    with pytest.raises(OSError, match="Windows refused the job for pytest"):
        mutate.failure(Path(), test)
    assert process.mock_calls[-2:] == [call.kill(), call.wait(timeout=limit)]


@pytest.mark.timeout(10)
def test_pytest_reports(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    checks = """import planted, pytest
@pytest.mark.skipif(planted.READS < 2, reason="No retries")
def test_retries(record_property):
    record_property("retries", planted.READS - 1)
    assert planted.READS <= 3"""
    (test := tmp_path / "bad syntax_test.py").write_text(checks, "utf-8")
    assert every_change(tmp_path, "READS = 1\n") == "planted.py:1: <module>: 1 -> 2\n"
    assert every_change(tmp_path, "READS = 3\n") == ""
    failed = "planted.py: the tests the check runs for it fail with no change\n"
    assert every_change(tmp_path, "A =\n") == failed
    assert "SyntaxError" in capsys.readouterr().err
    test.unlink()
    with pytest.raises(SyntaxError):
        every_change(tmp_path, "A =\n")
