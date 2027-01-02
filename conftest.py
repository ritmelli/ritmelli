import os
import subprocess
import sys
import types
import urllib.request
from collections.abc import Callable, Generator, Iterator, Sequence
from fnmatch import fnmatchcase
from itertools import count
from pathlib import Path
from typing import Any, NoReturn
from unittest.mock import Mock

import pytest
from xdist.scheduler import EachScheduling
from xdist.workermanage import WorkerController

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
FEWER = ("lf", "maxfail", "stepwise", "stepwise_skip", "stepwise_reset")
NEIGHBORS = 32
SEEN: list[str] = []
FOUND: list[set[str]] = []
REPORTED: set[str] = set()
NOT_IN_ALL = (
    "Not every process found this file, so a test may not have run. Run pytest again."
)
LEFT = "It did not run: its process died, and the next one did not find it."


class EachItsPart(EachScheduling):
    def add_node(self, node: WorkerController) -> None:
        super().add_node(node)
        if self.collection_is_completed:
            self._started.append(node)

    def add_node_collection(
        self,
        node: WorkerController,
        collection: Sequence[str],
        group_names: Sequence[str | None] | None = None,
    ) -> None:
        for dead, left in self._removed2pending.items():
            if dead.gateway.spec == node.gateway.spec:
                names = [self.node2collection[dead][index] for index in left]
                found = [name for name in names if name in collection]
                left[:] = map(collection.index, found)
                self.node2collection[dead] = list(collection)
                for name in sorted({*names} - {*found}):
                    fail(self.config, name, LEFT)
        super().add_node_collection(node, collection, group_names)
        self.node2collection[node] = list(collection)
        if self.node2pending[node]:
            self._started.remove(node)
        tests = {each for held in self.node2collection.values() for each in held}
        session(self.config).testscollected = len(tests)

    def remove_node(self, node: WorkerController) -> str | None:
        if not self.collection_is_completed:
            self.node2collection.pop(node, None)
        return super().remove_node(node)


def session(config: pytest.Config) -> Any:
    return config.pluginmanager.get_plugin("session")


def fail(config: pytest.Config, name: str, why: str) -> None:
    report = pytest.CollectReport(name, "failed", why, [])
    config.hook.pytest_collectreport(report=report)


def deal_the_files(config: pytest.Config) -> None:
    every_file = config.args_source is pytest.Config.ArgsSource.TESTPATHS
    fewer = any(config.getoption(name, None) for name in FEWER)
    load = config.getoption("numprocesses") and config.getoption("dist") == "load"
    if load and every_file and not fewer:
        workers = enumerate(config.option.tx)
        config.option.tx = [f"{worker}//part={part}" for part, worker in workers]
        config.option.dist = "each"


def pytest_configure_node(node: WorkerController) -> None:
    node.workerinput["part"] = node.gateway.spec.part


def pytest_xdist_make_scheduler(
    config: pytest.Config, log: object
) -> EachScheduling | None:
    return EachItsPart(config, log) if config.getoption("dist") == "each" else None


def pytest_testnodedown(node: WorkerController, error: object | None) -> None:
    if error:
        session(node.config).testsfailed += 1
        return
    FOUND.append({*node.workeroutput["files"]})
    differ = FOUND[0].union(*FOUND) - FOUND[0].intersection(*FOUND) - REPORTED
    REPORTED.update(differ)
    for file in sorted(differ):
        fail(node.config, file, NOT_IN_ALL)


@pytest.hookimpl(wrapper=True)
def pytest_collect_file(
    parent: pytest.Collector,
) -> Generator[None, list[pytest.Collector], list[pytest.Collector]]:
    found = yield
    worker: dict[str, Any] = getattr(parent.config, "workerinput", {})
    if not found or worker.get("part") is None:
        return found
    block = len(SEEN) // NEIGHBORS
    SEEN.append(found[0].nodeid)
    return found if block % worker["workercount"] == int(worker["part"]) else []


def pytest_configure(config: pytest.Config) -> None:
    """With CI set, pytest writes the whole difference of a failure, which can take
    longer than the timeout of pytest.ini and leave only a Timeout to read."""
    os.environ["CI"] = ""
    deal_the_files(config)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    getattr(session.config, "workeroutput", {})["files"] = SEEN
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
