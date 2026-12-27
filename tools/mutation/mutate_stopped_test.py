import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest import mock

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
HOLDER = """import socket, sys, time
with socket.socket() as sock:
    try:
        sock.bind(("127.0.0.1", int(sys.argv[1])))
    except OSError:
        print("busy", flush=True)
    else:
        sock.listen()
        print(sock.getsockname()[1], flush=True)
        time.sleep(30)
"""
READS = f"""import subprocess, sys, values
from pathlib import Path
def test_reads():
    held = Path("port")
    port = held.read_text() if held.exists() else "0"
    with subprocess.Popen([sys.executable, "-c", {HOLDER!r}, port], stdout=subprocess.PIPE, start_new_session=True) as helper:
        try:
            for _ in range(getattr(values, "READS", 1)):
                reply = helper.stdout.readline().strip()
                assert reply.isdigit()
                held.write_bytes(reply)
                Path("ready").touch()
        finally:
            helper.terminate()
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
    test.write_text(READS, "utf-8")
    values = tmp_path / "values.py"
    values.write_text("READS = 2\n", "utf-8")
    ready = tmp_path / "ready"

    def timed_out(process: subprocess.Popen[bytes], timeout: float) -> None:
        assert timeout == mutate.TESTS_TIMEOUT
        until = time.monotonic() + 10
        while not ready.exists() and time.monotonic() < until:
            time.sleep(0.01)
        assert ready.exists()
        raise subprocess.TimeoutExpired(process.args, timeout)

    with monkeypatch.context() as patch:
        patch.setattr(subprocess.Popen, "communicate", timed_out)
        caught = mutate.failure(tmp_path, [test])
        assert caught == f"the tests ran past {mutate.TESTS_TIMEOUT:.0f} s\n".encode()
    values.write_text("pass\n", "utf-8")
    assert mutate.failure(tmp_path, [test]) is None


@pytest.mark.parametrize("sent", [signal.SIGINT, signal.SIGTERM])
def test_a_stop_during_cleanup_waits_for_the_copy_and_restores_the_handlers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sent: signal.Signals
) -> None:
    cleanup = tempfile.TemporaryDirectory[str].cleanup
    before = signal.getsignal(sent)
    folders: list[Path] = []

    def stop() -> None:
        handler = signal.getsignal(sent)
        assert callable(handler)
        handler(sent, None)

    def during_run(*_: object) -> None:
        with pytest.raises(KeyboardInterrupt):
            stop()

    def interrupt(folder: tempfile.TemporaryDirectory[str]) -> None:
        stop()
        cleanup(folder)
        folders.append(Path(folder.name))

    monkeypatch.setattr(mutate, "changed", mock.Mock(return_value={"file.py": {1}}))
    monkeypatch.setattr(mutate, "copied", mock.Mock(return_value=tmp_path))
    monkeypatch.setattr(mutate, "survivors", during_run)
    monkeypatch.setattr(tempfile.TemporaryDirectory, "cleanup", interrupt)
    made = mock.Mock(wraps=tempfile.TemporaryDirectory)
    monkeypatch.setattr(tempfile, "TemporaryDirectory", made)
    with pytest.raises(KeyboardInterrupt):
        mutate.main(tmp_path, "HEAD")
    made.assert_called_once_with(ignore_cleanup_errors=True)
    assert signal.getsignal(sent) is before
    assert len(folders) == 1 and not folders[0].exists()


def test_a_refused_job_stops_pytest(monkeypatch: pytest.MonkeyPatch) -> None:
    process = mock.Mock()
    monkeypatch.setattr(mutate, "windows_job", mock.Mock(return_value=None))
    with pytest.raises(OSError, match="Windows refused the job for pytest"):
        mutate.isolate(process)
    process.kill.assert_called_once_with()
