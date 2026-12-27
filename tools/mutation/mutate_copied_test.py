import ctypes
import os
import signal
import subprocess
import sys
from ctypes import Array, c_uint32
from pathlib import Path
from unittest import mock
from unittest.mock import call

import mutate
import pytest
from mutate_stopped_test import KINDS, PYTEST_INI
from mutate_test import TOOL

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
    process = mock.MagicMock(pid=321)
    process.__enter__.return_value = process
    process.communicate.return_value = (b"", None)

    def interrupt(**_: object) -> None:
        handler = signal.getsignal(signal.SIGINT)
        assert callable(handler)
        handler(signal.SIGINT, None)

    def starting(command: list[str], **options: int) -> object:
        assert command[:4] == [sys.executable, "-B", str(TOOL), "--pytest"]
        assert (options["start_new_session"], options["creationflags"]) == (True, 0)
        if at_launch:
            interrupt()
        return process

    process.wait.return_value = -signal.SIGTERM
    if not at_launch:
        process.terminate.side_effect = interrupt
    monkeypatch.setattr(subprocess, "Popen", starting)
    monkeypatch.setattr(sys, "platform", "linux")
    with pytest.raises(KeyboardInterrupt):
        mutate.failure(tmp_path, [tmp_path / "test.py"])
    assert process.communicate.called is not at_launch
    process.terminate.assert_called_once_with()
    process.wait.assert_called_once_with(timeout=mutate.TESTS_TIMEOUT)
    process.terminate.side_effect = None
    for code in (0, mutate.TEST_FAILED):
        process.wait.return_value = code
        mutate.finish(process, None)
    process.wait.return_value = 1
    with pytest.raises(RuntimeError, match="pytest supervision failed"):
        mutate.finish(process, None)


def test_the_linux_supervisor_reaps_each_generation_even_on_a_stop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    libc, calls = mock.Mock(), mock.MagicMock()
    worker = calls.open.return_value.__enter__.return_value
    worker.wait.side_effect = lambda: signal.raise_signal(signal.SIGINT)
    worker.returncode = -9
    libc.prctl.return_value = 0
    calls.load.return_value = libc
    monkeypatch.setattr(ctypes, "CDLL", calls.load)
    monkeypatch.setattr(subprocess, "Popen", calls.open)
    monkeypatch.setattr(os, "waitpid", calls.wait)
    monkeypatch.setattr(mutate, "terminate", calls.end)
    children = mock.Mock()
    children.read_text.side_effect = ["318 712 ", "819 ", "", ""]
    monkeypatch.setattr(mutate, "Path", path := mock.Mock(return_value=children))
    args = ["--pytest", "test"]
    assert ctypes.c_ubyte(mutate.run(args)).value == mutate.TEST_FAILED
    children.read_text.assert_called_with("utf-8")
    path.assert_called_once_with("/proc/thread-self/children")
    calls.load.assert_called_once_with(None)
    libc.prctl.assert_called_once_with(36, 1, 0, 0, 0)
    calls.open.assert_called_once_with(["test"])
    worker.kill.assert_called_once_with()
    assert calls.mock_calls[-6:] == [
        item for p in (318, 712, 819) for item in (call.end(p), call.wait(p, 0))
    ]
    worker.wait.side_effect = None
    worker.returncode = 0
    assert mutate.run(args) == 0
    libc.prctl.return_value = -1
    with pytest.raises(OSError, match="cannot adopt"):
        mutate.run(args)


def test_the_windows_job_holds_pytest_before_it_runs_and_reports_who_is_left(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    process = mock.MagicMock(pid=321, returncode=1)
    process.__enter__.return_value = process
    process.communicate.return_value = (b"failed", None)
    opened = mock.Mock(return_value=process)
    job = mock.Mock(spec=mutate.WindowsJob, handle=123)
    steps = mock.Mock()
    steps.job.return_value = job

    def query(h: int, kind: int, counts: Array[c_uint32], size: int, out: None) -> int:
        assert (h, kind, len(counts), size, out) == (123, 1, 12, 48, None)
        counts[10] = next(left)
        return 1

    kernel = mock.Mock()
    kernel.QueryInformationJobObject.side_effect = query
    load = mock.Mock(return_value=kernel)
    clock = mock.Mock()
    left = iter([2, 1])
    clock.monotonic.side_effect = [0.0, mutate.TESTS_TIMEOUT - 1, mutate.TESTS_TIMEOUT]
    monkeypatch.setattr(mutate, "time", clock)
    monkeypatch.setattr(subprocess, "Popen", opened)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(mutate, "windows_job", steps.job)
    monkeypatch.setattr(mutate, "let_run", steps.resume)
    monkeypatch.setattr(ctypes, "WinDLL", load, raising=False)
    with pytest.raises(TimeoutError, match="programs started by pytest"):
        mutate.failure(tmp_path, [tmp_path / "test.py"])
    assert opened.call_args.kwargs["creationflags"] == mutate.CREATE_SUSPENDED
    assert opened.call_args.args[0][:3] == [sys.executable, "-B", "-m"]
    process.wait.assert_called_once_with(timeout=mutate.TESTS_TIMEOUT)
    [pause] = clock.sleep.call_args_list
    assert 0 < pause.args[0] < 1
    assert steps.mock_calls == [call.job(321), call.resume(321), call.job().end()]
    load.assert_called_once_with("kernel32")
    clock.monotonic.side_effect = None
    clock.monotonic.return_value = 0
    left = iter([0])
    mutate.finish(process, job)
    kernel.QueryInformationJobObject.side_effect = None
    kernel.QueryInformationJobObject.return_value = 0
    monkeypatch.setattr(ctypes, "WinError", OSError, raising=False)
    with pytest.raises(OSError):
        mutate.finish(process, job)


@pytest.mark.timeout(10)
def test_a_syntax_error_shows_what_its_tests_say_before_it_stops_the_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = tmp_path / "pytest.ini"
    config.write_bytes(PYTEST_INI.read_bytes())
    (tmp_path / "kinds.toml").write_text(KINDS, "utf-8")
    (tmp_path / "values_test.py").touch()
    (tmp_path / "values.py").write_text("A =\n", "utf-8")
    (tmp_path / "conftest.py").write_text("import values\n", "utf-8")
    assert mutate.survivors(tmp_path, "values.py", {1}, set()) == [
        "values.py: the tests the check runs for it fail with no change"
    ]
    assert "SyntaxError" in capsys.readouterr().err
    config.write_text("[pytest]\npython_files = *_measure.py\n", "utf-8")
    with pytest.raises(SyntaxError):
        mutate.survivors(tmp_path, "values.py", {1}, set())
