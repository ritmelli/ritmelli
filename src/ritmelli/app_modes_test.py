import functools
import json
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest

import ritmelli
from ritmelli import app
from ritmelli.machine import mic_setup
from ritmelli.machine.installed import MIC_MODE
from ritmelli.ports.analysis import child as analysis_child
from ritmelli.ports.voice_changer import child as voice_changer_child
from ritmelli.sources import child as source_child
from ritmelli.transports import contract, mock, run
from ritmelli.update import keys, manifest

MODULES = {
    "--contract": contract,
    "--mock": mock,
    "--run": run,
    "--source": source_child,
    "--voice-changer": voice_changer_child,
    "--analyze": analysis_child,
    MIC_MODE: mic_setup,
}
LIBRARIES = {"aiohttp", "numpy", "scipy"}
LOADED = "import sys, ritmelli.app; print(*sys.modules)"
LOADED_WAIT_S = 2


def test_each_mode_runs_the_main_of_its_module_with_the_arguments_after_it(
    monkeypatch: pytest.MonkeyPatch,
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
    assert (updater["manifest_url"], updater["apps"]) == (
        keys.MANIFEST_URL,
        [manifest.APP],
    )


def test_the_app_imports_the_module_of_a_mode_only_when_it_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PYTHONPATH", str(Path(ritmelli.__file__).parents[1]))
    started = [sys.executable, "-c", LOADED]
    done = subprocess.run(
        started, capture_output=True, text=True, check=True, timeout=LOADED_WAIT_S
    )
    modes = {module.__name__ for module in MODULES.values()}
    assert set(done.stdout.split()) & (modes | LIBRARIES) == set()
