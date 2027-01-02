import os
import subprocess
import sys
import types
import urllib.request
from collections.abc import Callable, Iterator
from fnmatch import fnmatchcase
from itertools import count
from pathlib import Path
from typing import Any, NoReturn
from unittest.mock import Mock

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


def pytest_configure() -> None:
    """With CI set, pytest writes the whole difference of a failure, which can take
    longer than the timeout of pytest.ini and leave only a Timeout to read."""
    os.environ["CI"] = ""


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
def no_proxy_of_the_pc(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(urllib.request, "getproxies", dict)
    monkeypatch.setattr(urllib.request, "proxy_bypass", Mock(return_value=False))


@pytest.fixture(autouse=True)
def no_unread_error(caplog: pytest.LogCaptureFixture) -> Iterator[None]:
    """asyncio only logs the error of a task or a future that nobody reads."""
    yield
    for when in ("setup", "call", "teardown"):
        for record in caplog.get_records(when):
            if "exception was never retrieved" in record.getMessage():
                pytest.fail(record.getMessage())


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
def frozen_exe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The installed exe in tmp_path, its folder passing the rule."""
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "ritmelli.exe"))
    reason = "ritmelli.machine.protected_folder.unprotected_reason"
    monkeypatch.setattr(reason, lambda: None)


@pytest.fixture
def recorded() -> Iterator[list[dict[str, Any]]]:
    """What the code of the test told ritmelli.diagnostics, in order."""
    from ritmelli.diagnostics import calls

    told: list[dict[str, Any]] = []
    calls.record_with(told.append)
    yield told
    calls.record_with(None)
