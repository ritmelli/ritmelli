import subprocess
import sys
import types
import urllib.request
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


# Throwaway, for a trial on Windows: only the tests of the link folder, five times, and a stuck loop fails by itself.
import asyncio  # noqa: E402
import os  # noqa: E402
import threading  # noqa: E402

FOLDER, STUCK_S, TOLD = "src/ritmelli/ports/session/", 8.0, []
REAL_RUN = asyncio.run


def chain(task):
    lines, at = [], task.get_coro()
    while at is not None:
        frame = getattr(at, "cr_frame", None) or getattr(at, "gi_frame", None) or getattr(at, "ag_frame", None)
        if frame:
            seen = {k: repr(v)[:40] for k, v in frame.f_locals.items() if k in ("at", "step", "due", "late", "start")}
            lines.append(f"      {frame.f_code.co_filename[-50:]}:{frame.f_lineno} {frame.f_code.co_name} {seen or ''}")
        at = getattr(at, "cr_await", None) or getattr(at, "gi_yieldfrom", None) or getattr(at, "ag_await", None)
    return lines


def watched_run(main, **how):
    done, loops = threading.Event(), []

    async def inner():
        loops.append(asyncio.get_running_loop())
        return await main

    def tell(loop):
        for task in asyncio.all_tasks(loop):
            TOLD.append(f"    {task.get_name()}")
            TOLD.extend(chain(task))
            task.cancel()
        vars(loop).pop("time", None)

    def watch():
        for _ in range(4):
            if done.wait(STUCK_S):
                return
            TOLD.append(f"STUCK for {STUCK_S:.0f} s: {os.environ.get('PYTEST_CURRENT_TEST')}")
            loops[0].call_soon_threadsafe(tell, loops[0])

    threading.Thread(target=watch, daemon=True).start()
    try:
        return REAL_RUN(inner(), **how)
    finally:
        done.set()


asyncio.run = watched_run


@pytest.fixture
def again(request):
    return request.param


def pytest_generate_tests(metafunc):
    path = metafunc.definition.path.as_posix()
    if FOLDER in path and "trial" not in path:
        metafunc.fixturenames.append("again")
        metafunc.parametrize("again", range(5), indirect=True)


def pytest_collection_modifyitems(items):
    items[:] = [each for each in items if FOLDER in each.path.as_posix()]


def pytest_terminal_summary(terminalreporter):
    terminalreporter.section("what the trial saw")
    for line in TOLD:
        terminalreporter.write_line(line)
