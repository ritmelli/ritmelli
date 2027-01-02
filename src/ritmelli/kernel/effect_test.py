import importlib
from dataclasses import dataclass
from pathlib import Path

import pytest

from ritmelli.audio.effects import SetMusicGain
from ritmelli.kernel import Effect, Event, runs
from ritmelli.kernel.effect import EFFECT_PACKAGES, Executor, executors
from ritmelli.ports.http.effects import Get
from ritmelli.sources.effects import SearchTracks
from ritmelli.storage.effects import SaveSettings

RESOLVE = """from dataclasses import dataclass

from ritmelli.kernel import Effect, Event


@dataclass(frozen=True)
class Resolve(Effect):
    ref: str


@dataclass(frozen=True)
class Resolved(Event):
    of: Resolve
    stream: str
"""


def planted_mock(effects: str) -> str:
    return f"""from {effects} import Resolve
from ritmelli.kernel import Emit, runs


@runs(Resolve, rail="sources")
def resolve(_effect: Resolve, _emit: Emit, /) -> None:
    pass
"""


def plant(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, "utf-8")


@dataclass(frozen=True)
class Resolve(Effect):
    ref: str


@dataclass(frozen=True)
class Resolved(Event):
    of: Resolve


@dataclass(frozen=True)
class TrackEnded(Event, feature="queue"):
    pass


def test_an_effect_takes_its_lane_by_name_and_an_event_its_feature() -> None:
    assert Resolve("mock:one", lane="deck.load").lane == "deck.load"
    assert (Resolved.feature, TrackEnded.feature) == (None, "queue")


def test_a_rail_that_does_not_exist_is_refused_with_the_five() -> None:
    with pytest.raises(ValueError) as refused:
        runs(Resolve, rail="disk")
    assert str(refused.value) == (
        "@runs(Resolve, rail='disk'): no such rail."
        " Use one of storage, sources, devices, general, sound."
    )


def test_a_mode_reads_only_the_effects_and_executors_of_its_packages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    plant(
        tmp_path,
        {
            "planted_left/effects.py": RESOLVE,
            "planted_kept/effects.py": RESOLVE,
            "planted_kept/mock.py": planted_mock("planted_kept.effects"),
        },
    )
    monkeypatch.syspath_prepend(tmp_path)
    with pytest.raises(ValueError) as refused:
        executors("mock", ("planted_left",))
    kept = importlib.import_module("planted_kept.mock")
    found = executors("mock", ("planted_kept",))
    assert found == {kept.Resolve: Executor(kept.Resolve, "sources", kept.resolve)}
    assert str(refused.value) == (
        "planted_left.effects.Resolve has no executor in --mock."
        " Add @runs(Resolve, rail=...) in a mock.py next to it."
    )


def test_two_executors_of_one_effect_are_refused_with_both_modules(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    plant(
        tmp_path,
        {
            "planted_runs/one/__init__.py": "",
            "planted_runs/one/effects.py": RESOLVE,
            "planted_runs/one/mock.py": planted_mock("planted_runs.one.effects"),
            "planted_runs/two/__init__.py": "",
            "planted_runs/two/mock.py": planted_mock("planted_runs.one.effects"),
        },
    )
    monkeypatch.syspath_prepend(tmp_path)
    with pytest.raises(ValueError) as refused:
        executors("mock", ("planted_runs",))
    assert str(refused.value) == (
        "planted_runs.one.effects.Resolve has two executors in --mock:"
        " in planted_runs.one.mock and in planted_runs.two.mock. Keep one."
    )


def test_the_mock_mode_finds_an_executor_in_each_of_the_four_effect_packages() -> None:
    found = executors("mock", EFFECT_PACKAGES)
    assert found.keys() >= {SetMusicGain, SaveSettings, SearchTracks, Get}
