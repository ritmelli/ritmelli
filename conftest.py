import subprocess
import sys
import types
from collections.abc import Callable, Iterator
from fnmatch import fnmatchcase
from itertools import count
from typing import Any, NoReturn

import pytest

PROGRAMS = (
    "ritmelli.machine.tasks.run",
    "ritmelli.machine.filter_dll.run",
    "ritmelli.machine.processes.launch",
)
REGISTRY_WRITES = (
    "winreg.CreateKeyEx",
    "winreg.SetValueEx",
    "winreg.DeleteValue",
    "winreg.DeleteKey",
)
ACTS = "{} acts on this PC. Fake it in the test: {}"
OPENS_A_PROCESS = (
    "subprocess.Popen opens a process, which can outlast the timeout of pytest.ini"
    " on a loaded PC. Mark the test with @pytest.mark.timeout(N), N the seconds it"
    " needs, measured."
)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    if exitstatus == pytest.ExitCode.NO_TESTS_COLLECTED:
        session.exitstatus = pytest.ExitCode.OK


def guard(failure: str, reached: list[str]) -> Callable[..., NoReturn]:
    def call(*_: object, **__: object) -> NoReturn:
        reached.append(failure)
        raise RuntimeError(failure)

    return call


@pytest.fixture
def real_registry() -> None:
    pass


@pytest.fixture
def real_data_base() -> None:
    pass


@pytest.fixture(autouse=True)
def no_real_effect(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    reached: list[str] = []
    ports: list[str] = list(PROGRAMS)
    if "real_data_base" not in request.fixturenames:
        ports.append("ritmelli.storage.legacy.folder.base")
    if sys.platform == "win32" and "real_registry" not in request.fixturenames:
        ports += REGISTRY_WRITES
    for port in ports:
        fake = f'monkeypatch.setattr("{port}", fake)'
        monkeypatch.setattr(port, guard(ACTS.format(port, fake), reached))
    if request.node.get_closest_marker("timeout") is None:
        opened = guard(OPENS_A_PROCESS, reached)
        monkeypatch.setattr(subprocess.Popen, "_execute_child", opened)
    fake = 'monkeypatch.setitem(sys.modules, "sounddevice", fake)'
    sound = guard(ACTS.format("sounddevice.query_hostapis", fake), reached)
    monkeypatch.setitem(
        sys.modules, "sounddevice", types.SimpleNamespace(query_hostapis=sound)
    )
    yield
    if reached:
        pytest.fail(reached[0])


@pytest.fixture(autouse=True)
def fresh_mocks() -> None:
    for each, mock in list(sys.modules.items()):
        if not fnmatchcase(each, "ritmelli.*.mock"):
            continue
        for name, kept in vars(mock).items():
            if isinstance(kept, list | dict) and not name.startswith("__"):
                kept.clear()
            elif isinstance(kept, count):
                setattr(mock, name, count(1))


@pytest.fixture
def recorded() -> Iterator[list[dict[str, Any]]]:
    """What the code of the test told ritmelli.diagnostics, in order."""
    from ritmelli.diagnostics import calls

    told: list[dict[str, Any]] = []
    calls.record_with(told.append)
    yield told
    calls.record_with(None)


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    import os

    if sys.platform == "win32" and os.environ.get("GITHUB_JOB") == "pytest":
        measure = [sys.executable, "proof/hole_measure.py"]
        done = subprocess.run(measure, capture_output=True, encoding="utf-8")
        terminalreporter.write_line(f"{done.stdout}{done.stderr}")
        terminalreporter.write_line(f"THE MEASURE exited with {done.returncode}")
