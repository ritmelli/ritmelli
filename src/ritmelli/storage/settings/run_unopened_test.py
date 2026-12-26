import os
import random
from pathlib import Path

import pytest

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.state import LibraryState
from ritmelli.features.mix.state import MixState
from ritmelli.kernel import Event, State
from ritmelli.storage import disk
from ritmelli.storage.effects import SaveSettings
from ritmelli.storage.settings import run

SLICES = (AutoplayState, MixState)
MARKED = ("library/settings.json",)
WHOLE = (
    b'{"version": 1, "values": {"mix.volume": 0.2, "autoplay.on": false}, "later": 7}'
)
CUT = WHOLE[:40]


def planted(folder: Path, data: bytes, /) -> Path:
    path = folder / "library" / "settings.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def opened(folder: Path, /) -> tuple[tuple[str, ...], float, bool]:
    state, _ = run.opened(folder, SLICES, State())
    return state[LibraryState].unread, state[MixState].volume, state[AutoplayState].on


def save(name: str, value: float | bool, /) -> None:
    events: list[Event] = []
    run.save_settings(SaveSettings(name, value), events.append)
    assert events == []


def beside(path: Path, /) -> dict[str, bytes]:
    others = (each for each in path.parent.iterdir() if each != path)
    return {each.name: each.read_bytes() for each in others}


@pytest.mark.parametrize("damaged", [CUT, b"", bytes(40)])
def test_a_file_that_does_not_open_is_marked_kept_beside_and_saved_over(
    damaged: bytes, tmp_path: Path
) -> None:
    path = planted(tmp_path, damaged)
    default = (MARKED, MixState().volume, AutoplayState().on)

    assert [opened(tmp_path), opened(tmp_path)] == [default, default]
    assert (path.read_bytes(), beside(path)) == (damaged, {})
    save("mix.volume", 0.3)
    save("autoplay.on", False)

    assert beside(path) == {"settings.unopened-1.json": damaged}
    assert opened(tmp_path) == ((), 0.3, False)


def test_a_copy_that_fails_leaves_the_file_and_the_next_save_brings_both_choices(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = planted(tmp_path, CUT)
    opened(tmp_path)

    def full(_: int) -> None:
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as patched:
        patched.setattr(os, "fsync", full)
        with pytest.raises(OSError, match="No space left"):
            save("mix.volume", 0.3)
    assert (path.read_bytes(), beside(path)) == (CUT, {})
    save("autoplay.on", False)

    assert beside(path) == {"settings.unopened-1.json": CUT}
    assert opened(tmp_path) == ((), 0.3, False)


def test_a_file_that_opens_again_by_the_first_save_keeps_its_settings_and_no_copy(
    tmp_path: Path,
) -> None:
    path = planted(tmp_path, CUT)
    opened(tmp_path)
    path.write_bytes(WHOLE)
    save("mix.volume", 0.3)

    assert beside(path) == {}
    values = {"mix.volume": 0.3, "autoplay.on": False}
    assert disk.read(path) == {"version": 1, "values": values, "later": 7}


def test_no_order_of_damage_saves_failed_writes_and_restarts_loses_a_damaged_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    draw = random.Random(1213)
    swap = os.replace
    fails: list[bool] = []

    def swapped(source: str, target: Path) -> None:
        if fails and fails.pop():
            raise OSError(28, "No space left on device")
        swap(source, target)

    def synced(_: int) -> None: ...

    monkeypatch.setattr(os, "replace", swapped)
    monkeypatch.setattr(os, "fsync", synced)
    for n in range(60):
        folder = tmp_path / str(n)
        path = planted(folder, WHOLE)
        _, start, _ = opened(folder)
        damages: set[bytes] = set()
        saved: float | None = start
        for _ in range(12):
            match draw.choice(("damage", "save", "fail", "restart")):
                case "damage":
                    damaged = CUT[: draw.randint(0, 3)]
                    damages = {*beside(path).values(), damaged}
                    path.write_bytes(damaged)
                    saved = None
                    if draw.random() < 0.5:
                        assert opened(folder)[0] == MARKED
                case "restart":
                    marked, volume, _ = opened(folder)
                    assert marked == (MARKED if saved is None else ())
                    assert volume == (MixState().volume if saved is None else saved)
                case step:
                    chosen = draw.randint(0, 100) / 100
                    fails[:] = [True, False][: draw.randint(1, 2)] * (step == "fail")
                    try:
                        save("mix.volume", chosen)
                        saved = chosen
                    except OSError:
                        fails.clear()
            copies = [*beside(path).values()]
            assert damages <= {path.read_bytes(), *copies}
            assert len(copies) == len({*copies})
