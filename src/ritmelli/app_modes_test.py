import faulthandler
import functools
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from queue import SimpleQueue
from typing import Any
from unittest.mock import Mock

import pytest

import ritmelli
from ritmelli import app
from ritmelli.app_test import HOOK
from ritmelli.app_test import frozen as frozen
from ritmelli.machine import build, mic_setup, update_hook
from ritmelli.machine.build_test import COMMIT
from ritmelli.machine.installed import MIC_MODE, UPDATE_MODE
from ritmelli.ports.analysis import child as analysis_child
from ritmelli.ports.process.child import open_child
from ritmelli.ports.session import child as session_child
from ritmelli.ports.voice_changer import child as voice_changer_child
from ritmelli.sources import child as source_child
from ritmelli.transports import contract, link, mock, run
from ritmelli.update import keys, manifest, run_state

MODULES = {
    "--contract": contract,
    "--link": link,
    "--mock": mock,
    "--run": run,
    "--source": source_child,
    "--voice-changer": voice_changer_child,
    "--session": session_child,
    "--analyze": analysis_child,
    MIC_MODE: mic_setup,
}
LIBRARIES = {"aiohttp", "numpy", "scipy"}
IMPORTED_AT_THE_TOP = {
    "ritmelli",
    "ritmelli.app",
    "ritmelli.machine",
    "ritmelli.machine.installed",
}
LOADED = "import sys, ritmelli.app; print(*sys.modules)"
WAIT_S = 5


@pytest.fixture
def stacks(recorded: object, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Each time a child mode asked for the stack of a native crash. Faked, since pytest
    keeps its own. The end of recorded takes away the stderr the mode chose."""
    asked: list[str] = []
    monkeypatch.setattr(faulthandler, "enable", lambda: asked.append("on"))
    return asked


def test_each_mode_runs_the_main_of_its_module_with_the_arguments_after_it(
    stacks: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[tuple[str, Sequence[str]]] = []

    def answer(mode: str, args: Sequence[str]) -> int:
        asked.append((mode, args))
        return len(asked)

    for mode, module in MODULES.items():
        monkeypatch.setattr(module, "main", functools.partial(answer, mode))
    answers = [app.main([mode, "x"]) for mode in MODULES]
    called = [(mode, ["x"]) for mode in MODULES]
    assert (answers, asked) == ([*range(1, len(MODULES) + 1)], called)


def test_describe_writes_what_the_update_trusts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app, "version", lambda: "0.900.1")
    described = tmp_path / "describe.json"
    assert app.main(["--describe", str(described)]) == 0
    updater = json.loads(described.read_text("utf-8"))["updater"]
    trusted = (keys.MANIFEST_URL, [manifest.APP])
    assert (updater["manifest_url"], updater["apps"]) == trusted


def test_describe_says_the_commit_of_the_exe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = build.Build("0.900.1", COMMIT, "test")
    monkeypatch.setattr(app, "version", lambda: built.version)
    monkeypatch.setattr(build, "build", lambda: built)
    described = tmp_path / "describe.json"
    assert app.main(["--describe", str(described)]) == 0
    assert json.loads(described.read_text("utf-8"))["commit"] == COMMIT


@pytest.mark.usefixtures("frozen")
def test_a_round_that_breaks_before_it_starts_fails_and_the_state_says_where(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app, "version", lambda: "0.900.1")
    damaged = ValueError("a damaged hook")
    monkeypatch.setattr(update_hook, "read", Mock(side_effect=[HOOK, damaged]))
    folder = tmp_path / "atualizacao"
    run_state.write(folder, {"estado": "instalando"})
    log = folder / "atualizador.log"
    log.mkdir()
    with pytest.raises(OSError, match=log.name) as refused:
        log.read_bytes()
    for broke in (refused.value, damaged):
        assert app.main([UPDATE_MODE]) == 70
        state: dict[str, Any] = run_state.read(folder)
        where, fault = state["fault"]["where"], state["fault"]["fault"]
        ours = [each["function"] for each in fault["frames"] if each["ours"]]
        assert (state["estado"], where, ours) == ("instalando", "round", ["_round"])
        assert fault["type"] == type(broke).__name__
        assert state["erro"] == f"{type(broke).__name__}: {broke}"


@pytest.mark.timeout(2 * WAIT_S)
def test_the_app_imports_the_module_of_a_mode_only_when_it_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PYTHONPATH", str(Path(ritmelli.__file__).parents[1]))
    lines = SimpleQueue[str]()
    started = open_child(
        [sys.executable, "-c", LOADED], lambda line: lines.put(line or ""), print, None
    )
    loaded = set(lines.get(timeout=WAIT_S).split())
    code = started.wait(WAIT_S)
    modules = {name for name in loaded if name.split(".")[0] == ritmelli.__name__}
    assert (code, modules, loaded & LIBRARIES) == (0, IMPORTED_AT_THE_TOP, set())
