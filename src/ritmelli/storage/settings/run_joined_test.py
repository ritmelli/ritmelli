import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.mix.state import MixState
from ritmelli.kernel import State
from ritmelli.kernel.codec import Json
from ritmelli.storage import disk
from ritmelli.storage.disk_rewrite_test import Outside
from ritmelli.storage.effects import SaveSettings
from ritmelli.storage.settings import run

SLICES = (AutoplayState, DevicesState, MixState)
CHOSEN: dict[str, Json] = {"mix.volume": 0.2, "devices.chosen_mic": "Usb mic"}


def whole(values: dict[str, Json], /, version: int = 1, **other: Json) -> bytes:
    return json.dumps({"version": version, "values": values, **other}).encode()


def opened(folder: Path, data: bytes = whole(CHOSEN, later=7), /) -> Path:
    path = folder / "library" / run.NAME
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(data)
    run.opened(folder, SLICES, State())
    return path


def save(name: str, value: float | bool | str, /) -> None:
    run.save_settings(SaveSettings(name, value), Mock(side_effect=AssertionError))


def test_a_whole_file_put_there_meanwhile_gives_what_the_run_lacks(
    tmp_path: Path,
) -> None:
    path = opened(tmp_path)
    theirs: dict[str, Json] = {"mix.volume": 0.9, "autoplay.on": False}
    path.write_bytes(whole(theirs, later=8, more=[1]))
    save("devices.chosen_mic", "Desk mic")
    path.unlink()
    save("mix.volume", 0.3)
    [kept] = (each for each in path.parent.iterdir() if each != path)
    assert kept.read_bytes() == whole(theirs, later=8, more=[1])

    values = {"mix.volume": 0.3, "autoplay.on": False, "devices.chosen_mic": "Desk mic"}
    assert disk.read(path) == {"version": 1, "values": values, "later": 7, "more": [1]}


def test_a_file_cut_or_newer_since_the_opening_is_saved_with_every_choice_of_the_run(
    tmp_path: Path,
) -> None:
    path = opened(tmp_path)
    for data in (b"{\n", whole({"mix.volume": 0.9, "autoplay.on": False}, version=2)):
        path.write_bytes(data)
        save("mix.volume", 0.3)
        values = {**CHOSEN, "mix.volume": 0.3}
        assert disk.read(path) == {"version": 1, "values": values, "later": 7}


def test_a_file_held_past_the_wait_of_a_save_takes_that_choice_with_the_next_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = opened(tmp_path)
    outside = Outside(path, monkeypatch)
    outside.holds(True)
    outside.at[120] = lambda: outside.holds(False)
    with pytest.raises(PermissionError):
        save("mix.volume", 0.4)
    save("autoplay.on", False)

    values = {**CHOSEN, "mix.volume": 0.4, "autoplay.on": False}
    assert disk.read(path) == {"version": 1, "values": values, "later": 7}
    assert len(outside.waits) == 120
    assert [each.name for each in path.parent.iterdir()] == [run.NAME]
