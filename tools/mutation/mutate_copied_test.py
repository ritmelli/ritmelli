import ctypes
import os
import signal
import subprocess
import sys
from pathlib import Path
from unittest import mock

import mutate
import pytest
from mutate_stopped_test import KINDS, PYTEST_INI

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

    def starting(*args: object, **options: int) -> object:
        assert (options["process_group"], options["creationflags"]) == (0, 0)
        if at_launch:
            interrupt()
        return process

    if not at_launch:
        process.wait.side_effect = interrupt
    kill = mock.Mock(side_effect=[None, None, ProcessLookupError])
    clock = mock.Mock()
    clock.monotonic.side_effect = [10.0, 11.0]
    monkeypatch.setattr(mutate, "time", clock)
    monkeypatch.setattr(subprocess, "Popen", starting)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(signal, "SIGKILL", 9, raising=False)
    monkeypatch.setattr(os, "kill", kill)
    with pytest.raises(KeyboardInterrupt):
        mutate.failure(tmp_path, [tmp_path / "test.py"])
    assert process.communicate.called is not at_launch
    process.wait.assert_called_once_with(timeout=mutate.TESTS_TIMEOUT)
    assert kill.call_args_list == [
        mock.call(-321, 9),
        mock.call(-321, 0),
        mock.call(-321, 0),
    ]
    [pause] = clock.sleep.call_args_list
    assert 0 < pause.args[0] < 1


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

    def query(
        handle: int,
        kind: int,
        counts: ctypes.Array[ctypes.c_uint32],
        size: int,
        out: None,
    ) -> int:
        assert (handle, kind, len(counts), size, out) == (123, 1, 12, 48, None)
        counts[10] = 1
        return 1

    kernel = mock.Mock()
    kernel.QueryInformationJobObject.side_effect = query
    load = mock.Mock(return_value=kernel)
    clock = mock.Mock()
    clock.monotonic.side_effect = [0.0, mutate.TESTS_TIMEOUT]
    monkeypatch.setattr(mutate, "time", clock)
    monkeypatch.setattr(subprocess, "Popen", opened)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(mutate, "windows_job", steps.job)
    monkeypatch.setattr(mutate, "let_run", steps.resume)
    monkeypatch.setattr(ctypes, "WinDLL", load, raising=False)
    with pytest.raises(TimeoutError, match="programs started by pytest"):
        mutate.failure(tmp_path, [tmp_path / "test.py"])
    assert opened.call_args.kwargs["creationflags"] == 4
    assert steps.mock_calls == [
        mock.call.job(321),
        mock.call.resume(321),
        mock.call.job().end(),
    ]
    load.assert_called_once_with("kernel32")
    kernel.QueryInformationJobObject.side_effect = None
    kernel.QueryInformationJobObject.return_value = 0
    monkeypatch.setattr(ctypes, "WinError", OSError, raising=False)
    with pytest.raises(OSError):
        mutate.active(job)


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
