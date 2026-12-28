import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import Mock, call

import mutate
import pytest

PYTEST_INI = Path(__file__).parents[2] / "pytest.ini"
KINDS = (
    '[[kind]]\nname = "catalog"\n'
    'paths = ["planted/*/**", "src/ritmelli/audio/effects.py"]\n'
    '[[kind]]\nname = "sound"\npaths = ["src/ritmelli/audio/**"]\n'
)
CATALOG_TEST = "src/ritmelli/features/catalog_test.py"
PATHS = (
    "src/ritmelli/audio/effects.py",
    "planted/a/planted.py",
    "src/ritmelli/audio/device.py",
)
SAME = "def same(a, b):\n    for equal in [a == b]:\n        return int(equal)\n"
HOLDER = """import socket, time
from pathlib import Path
port = Path("port")
sock = socket.create_server(("127.0.0.1", int(port.read_text()) if port.exists() else 0))
port.write_text(str(sock.getsockname()[1]))
if not Path("retry").exists():
    Path("ready").touch()
    time.sleep(30)
"""
LISTENER = f"""import subprocess, sys
def test_listen():
    subprocess.check_call([sys.executable, "-c", {HOLDER!r}], start_new_session=True)
"""


def test_a_survivor_shows_before_a_run_stopped_at_the_next_mutant(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "pytest.ini").write_bytes(PYTEST_INI.read_bytes())
    (tmp_path / "kinds.toml").write_text(KINDS, "utf-8")
    (tmp_path / "same.py").write_text(SAME, "utf-8")
    passing: list[None] = [None, None]

    def failure(root: Path, tests: list[Path]) -> None:
        if not passing:
            raise TimeoutError
        return passing.pop()

    monkeypatch.setattr(mutate, "failure", failure)
    shown = tmp_path / "shown"
    with shown.open("w", encoding="utf-8") as out:
        monkeypatch.setattr(sys, "stdout", out)
        with pytest.raises(TimeoutError):
            mutate.survivors(tmp_path, "same.py", {2, 3}, set())
        assert shown.read_text("utf-8") == "same.py:2: same: a == b -> a != b\n"


def test_a_file_the_catalog_kind_covers_runs_the_catalog_tests_and_another_does_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "pytest.ini").write_bytes(PYTEST_INI.read_bytes())
    (tmp_path / "kinds.toml").write_text(KINDS, "utf-8")
    for path in (*PATHS, CATALOG_TEST):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text("X = 1\n", "utf-8")
    ran: list[list[Path]] = []

    def failure(root: Path, tests: list[Path]) -> None:
        ran.append(tests)

    monkeypatch.setattr(mutate, "failure", failure)
    for path in PATHS:
        mutate.survivors(tmp_path, path, set(), set())
    catalog = [tmp_path / CATALOG_TEST]
    assert ran == [catalog, catalog, []]


@pytest.mark.timeout(20)
def test_a_timed_out_test_releases_its_childs_lock_before_the_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    test = tmp_path / "values_test.py"
    test.write_text(LISTENER, "utf-8")
    ready = tmp_path / "ready"
    wait = subprocess.Popen[bytes].wait
    forced_limit = 2

    def timed_out(process: subprocess.Popen[bytes], timeout: float) -> None:
        monkeypatch.setattr(subprocess.Popen, "wait", wait)
        assert timeout == mutate.TESTS_TIMEOUT
        while not ready.exists():
            assert process.poll() is None
            time.sleep(0.01)
        if sys.platform == "linux" and timeout == forced_limit:
            os.kill(process.pid, signal.SIGSTOP)
            assert os.WIFSTOPPED(os.waitpid(process.pid, os.WUNTRACED)[1])
        raise subprocess.TimeoutExpired(process.args, timeout)

    monkeypatch.setattr(subprocess.Popen, "wait", timed_out)
    assert mutate.failure(tmp_path, [test]) == b"the tests ran past 120 s\n"
    if sys.platform == "linux":
        ready.unlink()
        monkeypatch.setattr(subprocess.Popen, "wait", timed_out)
        with monkeypatch.context() as patch, pytest.raises(subprocess.TimeoutExpired):
            patch.setattr(mutate, "TESTS_TIMEOUT", forced_limit)
            mutate.failure(tmp_path, [test])
    (tmp_path / "retry").touch()
    assert mutate.failure(tmp_path, [test]) is None


@pytest.mark.parametrize("sent", [signal.SIGINT, signal.SIGTERM])
def test_a_stop_during_cleanup_waits_for_the_copy_and_restores_the_handlers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sent: signal.Signals
) -> None:
    before = signal.getsignal(sent)
    copy = tempfile.TemporaryDirectory()

    def interrupt(*copy_args: object) -> None:
        signal.raise_signal(sent)
        assert not copy_args
        type(copy).cleanup(copy)

    monkeypatch.setattr(mutate, "changed", Mock(return_value={"file.py": {1}}))
    monkeypatch.setattr(mutate, "copied", interrupt)
    monkeypatch.setattr(copy, "cleanup", interrupt)
    monkeypatch.setattr(tempfile, "TemporaryDirectory", make := Mock(return_value=copy))
    with pytest.raises(KeyboardInterrupt):
        mutate.main(tmp_path, "HEAD")
    assert signal.getsignal(sent) is before
    make.assert_called_once_with(ignore_cleanup_errors=True)
    assert not Path(copy.name).exists()


def test_a_refused_job_stops_pytest(monkeypatch: pytest.MonkeyPatch) -> None:
    process = Mock()
    monkeypatch.setattr(mutate, "windows_job", Mock(return_value=None))
    with pytest.raises(OSError, match="Windows refused the job for pytest"):
        mutate.isolate(process)
    assert process.mock_calls == [call.kill(), call.wait(timeout=mutate.TESTS_TIMEOUT)]
