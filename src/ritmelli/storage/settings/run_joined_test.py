import json
import tempfile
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


def whole(values: dict[str, Json], /, **other: Json) -> bytes:
    return json.dumps({"version": 1, "values": values, **other}).encode()


def opened(folder: Path, /) -> Path:
    path = folder / "library" / run.NAME
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(whole(CHOSEN, later=7))
    run.opened(folder, SLICES, State())
    return path


def save(name: str, value: float | bool | str, /) -> None:
    run.save_settings(SaveSettings(name, value), Mock(side_effect=AssertionError))


def test_a_whole_file_put_there_meanwhile_gives_what_the_run_lacks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = opened(tmp_path)
    theirs: dict[str, Json] = {"mix.volume": 0.9, "autoplay.on": False}
    path.write_bytes(whole(theirs, later=8, more=[1]))
    save("devices.chosen_mic", "Desk mic")
    path.unlink()
    save("devices.chosen_mic", "Lamp mic")
    [kept] = (each for each in path.parent.iterdir() if each != path)
    assert kept.read_bytes() == whole(theirs, later=8, more=[1])

    values = {**CHOSEN, "autoplay.on": False, "devices.chosen_mic": "Lamp mic"}
    assert disk.read(path) == {"version": 1, "values": values, "later": 7, "more": [1]}
    mkstemp = tempfile.mkstemp

    def only_one(prefix: str, suffix: str, dir: Path) -> tuple[int, str]:
        if [*path.parent.glob("*.tmp")]:
            raise OSError(28, "No space left on device")
        return mkstemp(prefix=prefix, suffix=suffix, dir=dir)

    def spaced(_: int) -> None:
        path.write_bytes(whole(values, later=7, more=[1]))

    Outside(path, monkeypatch).fsync.side_effect = spaced
    monkeypatch.setattr(tempfile, "mkstemp", only_one)
    save("mix.volume", 0.35)
    values["mix.volume"] = 0.35
    assert disk.read(path) == {"version": 1, "values": values, "later": 7, "more": [1]}


def test_a_file_cut_since_the_opening_is_saved_with_every_choice_of_the_run(
    tmp_path: Path,
) -> None:
    path = opened(tmp_path)
    path.write_bytes(b"{\n")
    save("mix.volume", 0.3)

    values = {**CHOSEN, "mix.volume": 0.3}
    assert disk.read(path) == {"version": 1, "values": values, "later": 7}


def test_a_failed_save_keeps_its_choice_and_nothing_of_what_the_file_had(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = opened(tmp_path)
    outside = Outside(path, monkeypatch)
    path.write_bytes(whole({"autoplay.on": False}))
    outside.swaps = True
    with pytest.raises(PermissionError):
        save("mix.volume", 0.4)
    outside.swaps = False
    path.write_bytes(whole({"autoplay.on": True}))
    save("devices.chosen_mic", "Desk mic")

    values = {"mix.volume": 0.4, "devices.chosen_mic": "Desk mic", "autoplay.on": True}
    assert disk.read(path) == {"version": 1, "values": values, "later": 7}
