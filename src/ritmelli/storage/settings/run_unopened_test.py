import json
import os
import random
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock

import pytest

from ritmelli.features.library.state import LibraryState
from ritmelli.features.mix.state import MixState
from ritmelli.kernel import State
from ritmelli.kernel.codec import Json
from ritmelli.storage import disk
from ritmelli.storage.disk_rewrite_test import Outside
from ritmelli.storage.settings import run
from ritmelli.storage.settings.run_joined_test import CHOSEN, SLICES, save, whole
from ritmelli.storage.settings.run_kept_test import FIRST, beside

MARKED = ("library/settings.json",)
WHOLE = whole(CHOSEN, later=7)
CUT = WHOLE[:40]


def planted(folder: Path, data: bytes, /) -> Path:
    path = folder / "library" / run.NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def opened(folder: Path, /) -> tuple[tuple[str, ...], float]:
    state, _ = run.opened(folder, SLICES, State())
    return state[LibraryState].unread, state[MixState].volume


@pytest.mark.parametrize("damaged", [CUT, b"", bytes(40)])
def test_a_file_that_does_not_open_is_marked_kept_beside_and_saved_over(
    damaged: bytes, tmp_path: Path
) -> None:
    path = planted(tmp_path, damaged)
    default = (MARKED, MixState().volume)

    assert [opened(tmp_path), opened(tmp_path)] == [default, default]
    assert (path.read_bytes(), beside(path)) == (damaged, {})
    save("mix.volume", 0.3)
    save("autoplay.on", False)

    values: dict[str, Json] = {"mix.volume": 0.3, "autoplay.on": False}
    assert beside(path) == {FIRST: damaged}
    assert disk.read(path) == {"version": 1, "values": values}
    assert opened(tmp_path) == ((), 0.3)


def test_a_save_that_fails_keeps_its_choice_and_the_file_put_there_next_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = planted(tmp_path, CUT)
    opened(tmp_path)
    with monkeypatch.context() as patched:
        outside = Outside(path, patched)
        outside.reads = True
        with pytest.raises(PermissionError):
            save("mix.volume", 0.3)
        assert len(outside.waits) == 99
        outside.reads = False
        patched.setattr(os, "fsync", Mock(side_effect=OSError(28, "No space left")))
        with pytest.raises(OSError, match="No space left"):
            save("devices.chosen_mic", "Desk mic")
    assert (path.read_bytes(), beside(path)) == (CUT, {})
    path.write_bytes(WHOLE)
    save("autoplay.on", False)

    assert beside(path) == {FIRST: WHOLE}
    mine = {"mix.volume": 0.3, "devices.chosen_mic": "Desk mic", "autoplay.on": False}
    values = {**CHOSEN, **mine}
    assert disk.read(path) == {"version": 1, "values": values, "later": 7}


def test_a_file_refused_as_the_app_opens_is_waited_for_once_and_goes_only_once_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = planted(tmp_path, WHOLE)
    outside = Outside(path, monkeypatch)
    outside.holds(True)
    outside.at[99] = lambda: outside.holds(False)
    assert opened(tmp_path) == ((), 0.2)
    outside.holds(True)
    assert opened(tmp_path) == (MARKED, MixState().volume)
    for held in (True, False):
        outside.swaps = held
        with pytest.raises(PermissionError, match="Permission denied"):
            save("mix.volume", 0.3)
    assert len(outside.waits) == 198
    outside.holds(False)
    assert (path.read_bytes(), beside(path)) == (WHOLE, {})
    save("devices.chosen_headphones", "default")
    outside.reads = True
    save("autoplay.on", False)
    outside.holds(True)
    outside.at[248] = lambda: outside.holds(False)
    save("mix.volume", 0.4)
    assert len(outside.waits) == 248

    values = {**CHOSEN, "mix.volume": 0.3, "devices.chosen_headphones": "default"}
    kept = beside(path)
    assert (len(kept), kept[FIRST]) == (2, WHOLE)
    second = disk.parsed(kept["settings.unopened-2.json"])
    assert second == {"version": 1, "values": values, "later": 7}


def test_no_order_of_damage_restarts_and_failed_saves_loses_a_file_or_a_choice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    draw = random.Random(1213)
    replace, full, known = os.replace, [False], list[bytes]()

    def swapped(source: Path, target: Path) -> None:
        if target.name == run.NAME != source.name:
            if full[0]:
                raise OSError(28, "No space left on device")
            assert target.read_bytes() in (*known, *beside(target).values())
        replace(source, target)

    monkeypatch.setattr(os, "replace", swapped)
    monkeypatch.setattr(os, "fsync", int)
    others = (CUT, b"", whole({"mix.volume": 0.9}), whole({}, version=2))
    for n in range(60):
        path = planted(tmp_path / str(n), WHOLE)
        volume = opened(tmp_path / str(n))[1]
        known[:] = [WHOLE]
        for _ in range(12):
            match draw.choice(("other", "restart", "save", "full")):
                case "other":
                    path.write_bytes(draw.choice(others))
                case "restart":
                    marked, volume = opened(tmp_path / str(n))
                    known[:] = [] if marked else [path.read_bytes()]
                case step:
                    volume, full[0] = draw.randint(0, 100) / 100, step == "full"
                    with pytest.raises(OSError) if full[0] else nullcontext():
                        save("mix.volume", volume)
                    if not full[0]:
                        known[:] = [path.read_bytes()]
                        assert json.loads(known[0])["values"]["mix.volume"] == volume
