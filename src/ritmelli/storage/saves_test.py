import random
from contextlib import nullcontext
from dataclasses import asdict
from pathlib import Path

import pytest

from ritmelli.features.library.on_save_turned import save_turned
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.mix.state import MixState
from ritmelli.kernel import Event, State
from ritmelli.kernel.codec import Json
from ritmelli.storage import disk
from ritmelli.storage.effects import SaveSettings, SaveShelf, SaveTurned
from ritmelli.storage.settings.run import save_settings
from ritmelli.storage.shelf.run import save_shelf
from ritmelli.storage.start import load

SHELF = "library/shelf.json"
SETTINGS = "library/settings.json"


def test_each_failed_write_raises_and_a_file_is_told_once_while_it_lacks_a_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    draw, full = random.Random(2207), list[str]()
    write_bytes = disk.write_bytes

    def written(path: Path, data: bytes, /) -> None:
        if path.relative_to(tmp_path).as_posix() in full:
            raise OSError(draw.choice((5, 13, 28)), "The write failed")
        write_bytes(path, data)

    monkeypatch.setattr(disk, "write_bytes", written)
    load((LibraryState, MixState), tmp_path)
    state, asked = State(), dict[str, Json]()
    for step in range(80):
        full = draw.sample((SHELF, SETTINGS), draw.randint(0, 2))
        before, turned = state, list[Event]()
        file = draw.choice((SHELF, SETTINGS))
        failure = pytest.raises(OSError, match="The write failed")
        with failure if file in full else nullcontext():
            if file == SHELF:
                record = Record("r1", f"T{step}", None, None, None, None, "2000")
                rows: list[Json] = [asdict(record)]
                asked[SHELF] = {"version": 1, "records": rows, "imported": []}
                save_shelf(SaveShelf((record,)), turned.append)
            else:
                level = step / 100
                asked[SETTINGS] = {"version": 1, "values": {"mix.volume": level}}
                save_settings(SaveSettings("mix.volume", level), turned.append)
        for event in turned:
            assert isinstance(event, SaveTurned)
            state = save_turned(state, event).state
        behind = {each for each in asked if disk.read(tmp_path / each) != asked[each]}
        assert {*state[LibraryState].unsaved} == behind
        assert len(turned) == (state != before)
