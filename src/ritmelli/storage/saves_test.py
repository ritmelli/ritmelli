import random
from collections.abc import Callable, Iterator, Sequence
from contextlib import nullcontext
from dataclasses import asdict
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
EMPTY = (
    SaveShelf(()),
    SaveSettings("mix.volume", 0.0),
    SaveSettings("devices.chosen_headphones", ""),
    SaveSettings("mix.auto_level", False),
    SaveSettings("telemetry.choice", None),
)


def by_half(draw: random.Random) -> str:
    return SHELF if draw.random() < 0.5 else SETTINGS


def by_choice(draw: random.Random) -> str:
    return draw.choice((SHELF, SETTINGS))


def changes(
    draw: random.Random, picked: Callable[[random.Random], str]
) -> Iterator[tuple[Sequence[str], SaveShelf | SaveSettings]]:
    for step in range(80):
        full = draw.sample((SHELF, SETTINGS), draw.randint(0, 2))
        if picked(draw) == SHELF:
            record = Record("r1", f"T{step}", None, None, None, None, "2000")
            yield full, SaveShelf((record,))
        else:
            yield full, SaveSettings("mix.volume", step / 100)
    yield (), SaveShelf((Record("r1", "Last", None, None, None, None, "2000"),))
    for each in EMPTY:
        yield (SHELF, SETTINGS), each
        yield (), each


@pytest.mark.parametrize("picked", [by_half, by_choice])
def test_each_failed_write_raises_and_a_file_is_told_once_while_it_lacks_a_change(
    picked: Callable[[random.Random], str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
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
    for full, change in changes(draw, picked):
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
        assert (file in behind) == (file in full)
        assert len(turned) == (state != before)
