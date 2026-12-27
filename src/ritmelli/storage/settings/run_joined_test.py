import json
import tempfile
from functools import partial
from pathlib import Path
from unittest.mock import Mock

import pytest

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.mix.state import MixState
from ritmelli.kernel import State
from ritmelli.kernel.codec import Json
from ritmelli.storage import disk
from ritmelli.storage.disk_before_test import REFUSED, Outside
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
    tmp_path: Path,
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


def test_a_change_made_during_a_save_goes_in_with_the_next_one_and_the_last_wins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = opened(tmp_path)
    path.write_bytes(whole({"autoplay.on": True}, more=1))
    outside = Outside(path, monkeypatch)

    def changed(_: int) -> None:
        path.write_bytes(whole({"autoplay.on": False, "mix.volume": 0.9}, other=2))

    outside.fsync.side_effect = changed
    save("mix.volume", 0.3)
    outside.fsync.side_effect = None

    values = {**CHOSEN, "mix.volume": 0.3, "autoplay.on": True}
    assert disk.read(path) == {"version": 1, "values": values, "later": 7, "more": 1}
    path.unlink()
    save("devices.chosen_mic", "Desk mic")
    values |= {"devices.chosen_mic": "Desk mic", "autoplay.on": False}
    unknown = {"later": 7, "more": 1, "other": 2}
    assert disk.read(path) == {"version": 1, "values": values, **unknown}


def test_a_save_writes_once_and_has_every_try_of_the_swap_whatever_happens_meanwhile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = opened(tmp_path)
    outside, mkstemp = Outside(path, monkeypatch), tempfile.mkstemp

    def only_one(prefix: str, suffix: str, dir: Path) -> tuple[int, str]:
        if [*path.parent.glob("*.tmp")]:
            raise OSError(28, "No space left on device")
        return mkstemp(prefix=prefix, suffix=suffix, dir=dir)

    def written(write: float, data: bytes, _: int) -> None:
        outside.now += write
        outside.reads = False
        path.write_bytes(data)

    monkeypatch.setattr(tempfile, "mkstemp", only_one)
    monkeypatch.setattr(Path, "unlink", Mock(side_effect=REFUSED))
    same, spaced, theirs = (whole(CHOSEN), whole(CHOSEN) + b"\n", whole({"other.a": 1}))
    rows = (
        (0.00012, 0.009, 0.995, same, False),
        (0.0, 0.009, 0.0, spaced, False),
        (0.002, 0.009, 0.998, spaced, False),
        (0.0, 0.3, 1.1, same, False),
        (0.0, 0.98, 1.03, same, False),
        (0.0, 1.2, 1.25, same, False),
        (0.0, 1.2, 0.0, same, True),
        (0.0, 1.2, 0.0, theirs, False),
    )
    for n, (read, write, until, data, refused) in enumerate(rows):
        outside.now, outside.slow, outside.until = 0.0, read, until
        outside.reads = refused
        outside.at[len(outside.waits) + 50] = partial(path.write_bytes, data)
        outside.fsync.side_effect = partial(written, write, data)
        save("mix.volume", n / 10)
        values = {**CHOSEN, "mix.volume": n / 10}
        assert disk.read(path) == {"version": 1, "values": values, "later": 7}

    assert outside.fsync.call_count == len(rows)
