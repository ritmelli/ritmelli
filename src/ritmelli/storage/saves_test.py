import random
from collections.abc import Sequence
from contextlib import nullcontext
from dataclasses import asdict, replace
from pathlib import Path

import pytest

from ritmelli.features.devices.state import DevicesState
from ritmelli.features.library.on_save_turned import save_turned
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.mix.state import MixState
from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.kernel import Event, State
from ritmelli.kernel.codec import Json
from ritmelli.storage import disk
from ritmelli.storage.effects import SaveSettings, SaveShelf, SaveTurned
from ritmelli.storage.settings.run import save_settings
from ritmelli.storage.shelf.run import save_shelf
from ritmelli.storage.start import load

SHELF = "library/shelf.json"
SETTINGS = "library/settings.json"
SLICES = (LibraryState, MixState, DevicesState, TelemetryState)
ONE = Record("r1", "One", None, None, None, None, "2000")
CHANGES = (
    SaveShelf((ONE,)),
    SaveShelf((replace(ONE, title="Renamed"),)),
    SaveShelf(()),
    SaveSettings("mix.volume", 0.5),
    SaveSettings("mix.volume", 0.0),
    SaveSettings("mix.auto_level", False),
    SaveSettings("mix.auto_level", True),
    SaveSettings("devices.chosen_headphones", "usb"),
    SaveSettings("devices.chosen_headphones", ""),
    SaveSettings("telemetry.choice", "off"),
    SaveSettings("telemetry.choice", None),
)


def test_each_failed_write_raises_and_a_file_is_told_once_while_it_lacks_a_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    draw = random.Random(2207)
    full: Sequence[str] = ()
    write_bytes = disk.write_bytes

    def written(path: Path, data: bytes, /) -> None:
        if path.relative_to(tmp_path).as_posix() in full:
            raise OSError(draw.choice((5, 13, 28)), "The write failed")
        write_bytes(path, data)

    monkeypatch.setattr(disk, "write_bytes", written)
    load(SLICES, tmp_path)
    state, asked, values = State(), dict[str, Json](), dict[str, Json]()
    for step in range(200):
        drawn = step >= len(CHANGES)
        change = draw.choice(CHANGES) if drawn else CHANGES[step]
        full = draw.sample((SHELF, SETTINGS), draw.randint(0, 2)) if drawn else ()
        before, turned = state, list[Event]()
        file = SHELF if isinstance(change, SaveShelf) else SETTINGS
        failure = pytest.raises(OSError, match="The write failed")
        with failure if file in full else nullcontext():
            if isinstance(change, SaveShelf):
                rows: list[Json] = [asdict(record) for record in change.shelf]
                asked[SHELF] = {"version": 1, "records": rows, "imported": []}
                save_shelf(change, turned.append)
            else:
                values[change.name] = change.value
                asked[SETTINGS] = {"version": 1, "values": {**values}}
                save_settings(change, turned.append)
        for event in turned:
            assert isinstance(event, SaveTurned)
            state = save_turned(state, event).state
        behind = {each for each in asked if disk.read(tmp_path / each) != asked[each]}
        assert {*state[LibraryState].unsaved} == behind
        assert file in full or file not in behind
        assert len(turned) == (state != before)


def test_a_change_put_back_on_a_full_disk_leaves_nothing_unsaved_but_another_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(*_: object) -> None:
        raise OSError(28, "No space left on device")

    load(SLICES, tmp_path)
    save_shelf(SaveShelf((ONE,)), print)
    values: Json = {"mix.volume": 0.5, "mix.gone": 1}
    disk.write(tmp_path / SETTINGS, {"version": 1, "values": values})
    load(SLICES, tmp_path)
    monkeypatch.setattr(disk, "write_bytes", full)
    turned: list[Event] = []
    for name, value, count in (
        ("mix.volume", 1.0, 1),
        ("mix.auto_level", False, 1),
        ("mix.volume", 0.5, 1),
        ("mix.auto_level", True, 2),
    ):
        with pytest.raises(OSError, match="No space left"):
            save_settings(SaveSettings(name, value), turned.append)
        assert len(turned) == count
    for shelf in (), (ONE,):
        with pytest.raises(OSError, match="No space left"):
            save_shelf(SaveShelf(shelf), turned.append)
    told = ((file, unsaved) for file in (SETTINGS, SHELF) for unsaved in (True, False))
    assert turned == [SaveTurned(file, unsaved) for file, unsaved in told]
