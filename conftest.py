import subprocess
import sys
import types
import urllib.request
from collections.abc import Callable, Generator, Iterator, Sequence
from fnmatch import fnmatchcase
from itertools import count
from pathlib import Path
from typing import Any, NoReturn

import pytest
from xdist.scheduler import EachScheduling
from xdist.workermanage import WorkerController, parse_tx_spec_config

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
NEIGHBORS = 32
PLACES: dict[Path, int] = {}


class EachItsPart(EachScheduling):
    def add_node_collection(
        self,
        node: WorkerController,
        collection: Sequence[str],
        group_names: Sequence[str | None] | None = None,
    ) -> None:
        replaces_one_that_died = self.collection_is_completed
        super().add_node_collection(node, collection, group_names)
        self.node2collection[node] = list(collection)
        if replaces_one_that_died and not self.node2pending[node]:
            self._started.append(node)
        tests = {each for held in self.node2collection.values() for each in held}
        session(self.config).testscollected = len(tests)


def session(config: pytest.Config) -> Any:
    return config.pluginmanager.get_plugin("session")


def pytest_configure(config: pytest.Config) -> None:
    every_file = config.args_source is pytest.Config.ArgsSource.TESTPATHS
    wants_fewer = config.getoption("lf", False) or config.getoption("maxfail")
    if config.getoption("dist", "no") == "load" and every_file and not wants_fewer:
        workers = enumerate(parse_tx_spec_config(config))
        config.option.tx = [f"{worker}//part={part}" for part, worker in workers]
        config.option.dist = "each"


@pytest.hookimpl(optionalhook=True)
def pytest_configure_node(node: WorkerController) -> None:
    node.workerinput["part"] = node.gateway.spec.part


@pytest.hookimpl(optionalhook=True)
def pytest_xdist_make_scheduler(
    config: pytest.Config, log: object
) -> EachScheduling | None:
    return EachItsPart(config, log) if config.getoption("dist") == "each" else None


@pytest.hookimpl(optionalhook=True)
def pytest_testnodedown(node: WorkerController, error: object | None) -> None:
    if error:
        session(node.config).testsfailed += 1


@pytest.hookimpl(wrapper=True)
def pytest_collect_file(
    file_path: Path, parent: pytest.Collector
) -> Generator[None, list[pytest.Collector], list[pytest.Collector]]:
    found = yield
    worker: dict[str, Any] = getattr(parent.config, "workerinput", {})
    if not found or worker.get("part") is None:
        return found
    block = PLACES.setdefault(file_path, len(PLACES)) // NEIGHBORS
    return found if block % worker["workercount"] == int(worker["part"]) else []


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
