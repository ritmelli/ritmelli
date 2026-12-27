import json
import tempfile
from functools import partial
from pathlib import Path
from unittest.mock import Mock

import pytest

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.mix.state import MixState
from ritmelli.kernel import Event, State
from ritmelli.kernel.codec import Json
from ritmelli.storage import disk
from ritmelli.storage.disk_before_test import REFUSED, Outside
from ritmelli.storage.effects import SaveSettings, SaveTurned
from ritmelli.storage.saves_test import SETTINGS
from ritmelli.storage.settings import run

SLICES = (AutoplayState, DevicesState, MixState)
CHOSEN: dict[str, Json] = {"mix.volume": 0.2, "devices.chosen_mic": "Usb mic"}


def whole(values: dict[str, Json], /, **other: Json) -> bytes:
    return json.dumps({"version": 1, "values": values, **other}).encode()


def opened(folder: Path, /) -> Path:
    path = folder / SETTINGS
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
    path.write_bytes(whole({"mix.volume": 0.9, "autoplay.on": False}, later=8, more=1))
    save("devices.chosen_mic", "Desk mic")
    save("devices.chosen_mic", "Lamp mic")
    values = {**CHOSEN, "devices.chosen_mic": "Lamp mic"}
    first = {"version": 1, "values": {**values, "autoplay.on": False}, "later": 7}
    assert disk.read(path) == {**first, "more": 1}

    path.write_bytes(whole({"autoplay.on": True}, other=2))
    save("mix.volume", 0.3)
    values["mix.volume"] = 0.3
    second = {"version": 1, "values": {**values, "autoplay.on": True}, "later": 7}
    assert disk.read(path) == {**second, "other": 2}
    path.write_bytes(whole({}))
    save("mix.volume", 0.3)
    assert disk.read(path) == {"version": 1, "values": values, "later": 7}


def test_a_cut_file_is_replaced_with_the_runs_choices(tmp_path: Path) -> None:
    path = opened(tmp_path)
    path.write_bytes(b"{\n")
    save("mix.volume", 0.3)
    values = {**CHOSEN, "mix.volume": 0.3}
    assert disk.read(path) == {"version": 1, "values": values, "later": 7}


def test_a_failed_save_keeps_its_choice_and_nothing_of_what_the_file_had(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    disk.write(tmp_path / "library" / "config.json", {"volume_auto": False})
    path = opened(tmp_path)
    outside = Outside(path, monkeypatch)
    path.write_bytes(whole({"autoplay.on": False}))
    events: list[Event] = []
    outside.swaps = True
    with pytest.raises(PermissionError):
        run.save_settings(SaveSettings("mix.volume", 0.4), events.append)
    assert events == [SaveTurned(SETTINGS, True)]
    failed = run.memory[0]
    outside.swaps = False
    path.write_bytes(whole({"autoplay.on": True}))
    run.save_settings(SaveSettings("devices.chosen_mic", "Desk mic"), events.append)

    assert events[1:] == [SaveTurned(SETTINGS, False)]
    values = {"mix.volume": 0.4, "devices.chosen_mic": "Desk mic", "autoplay.on": True}
    assert disk.read(path) == {"version": 1, "values": values, "later": 7}

    assert failed.theirs == ({}, {})
    path.write_bytes(whole({"autoplay.on": False, "mix.auto_level": "bad", "x": 1}))
    save("mix.volume", 0.4)
    outside.fsync.side_effect = OSError(28, "No space left on device")
    for name, saved in (("autoplay.on", False), ("mix.auto_level", True)):
        for value, expected in ((saved, None), (not saved, True), (saved, False)):
            events.clear()
            with pytest.raises(OSError, match="No space left"):
                run.save_settings(SaveSettings(name, value), events.append)
            wanted = [] if expected is None else [SaveTurned(SETTINGS, expected)]
            assert events == wanted


def test_a_change_made_during_a_save_goes_in_with_the_next_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = opened(tmp_path)
    outside = Outside(path, monkeypatch)
    true: dict[str, Json] = {"autoplay.on": True}
    false: dict[str, Json] = {"autoplay.on": False}
    none: dict[str, Json] = {}
    on, off = whole(true), whole(false)

    def written(data: bytes, refused: bool, _: int) -> None:
        path.write_bytes(data)
        outside.reads = refused

    def held(_: int) -> None:
        outside.holds(True)

    rows = (
        (off, False, False, false),
        (off, False, True, false),
        (None, False, False, false),
        (off, True, False, true),
        (whole(CHOSEN), False, False, none),
    )
    for last, refused, next_refused, after in rows:
        outside.fsync.side_effect = partial(written, last or path.read_bytes(), refused)
        path.write_bytes(on)
        for theirs in (true, after, after):
            save("mix.volume", 0.2)
            outside.reads = False
            saved = disk.read(path)
            assert isinstance(saved, dict)
            assert saved["values"] == {**CHOSEN, **theirs}
            outside.fsync.side_effect = partial(written, path.read_bytes(), False)
            outside.reads = next_refused
        outside.reads = False

    outside.swaps, waits = True, len(outside.waits)
    outside.at[waits + 1] = partial(path.write_bytes, off)
    outside.at[waits + 2] = lambda: (path.write_bytes(b"{"), outside.holds(False))
    outside.at[waits + 3] = lambda: outside.holds(False)
    save("mix.volume", 0.2)
    outside.fsync.side_effect = held
    save("mix.volume", 0.2)
    outside.fsync.side_effect = None
    save("mix.volume", 0.2)
    assert len(outside.waits) == waits + 3
    assert disk.read(path) == {"version": 1, "values": CHOSEN | false, "later": 7}
    path.rename(tmp_path / run.NAME)
    save("mix.volume", 0.2)
    assert disk.read(path) == {"version": 1, "values": CHOSEN, "later": 7}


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
        outside.fsync.side_effect = partial(written, write, data)
        save("mix.volume", n / 10)
        values = {**CHOSEN, "mix.volume": n / 10}
        assert disk.read(path) == {"version": 1, "values": values, "later": 7}

    assert outside.fsync.call_count == len(rows)
