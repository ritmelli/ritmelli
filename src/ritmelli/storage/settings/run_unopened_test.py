import os
import tomllib
from functools import partial
from pathlib import Path
from unittest.mock import Mock

import pytest

from ritmelli.features.library.state import LibraryState
from ritmelli.features.mix.state import MixState
from ritmelli.kernel import State
from ritmelli.kernel.codec import Json
from ritmelli.storage import disk
from ritmelli.storage.disk_before_test import WAITS, Outside
from ritmelli.storage.settings import run
from ritmelli.storage.settings.run_joined_test import CHOSEN, SLICES, save, whole
from ritmelli.storage.settings.run_kept_test import FIRST, beside

MARKED = ("library/settings.json",)
WHOLE = whole(CHOSEN, later=7)
CUT = WHOLE[:40]
PIECE = Path(__file__).parents[4] / "ui" / "src" / "pieces" / "shelf"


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
    damaged: bytes, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = planted(tmp_path, damaged)
    default = (MARKED, MixState().volume)

    assert [opened(tmp_path), opened(tmp_path)] == [default, default]
    assert (path.read_bytes(), beside(path)) == (damaged, {})
    copy = Outside(path.with_name(FIRST), monkeypatch)
    copy.reads = True
    save("mix.volume", 0.3)
    copy.reads = False
    save("autoplay.on", False)

    values: dict[str, Json] = {"mix.volume": 0.3, "autoplay.on": False}
    assert beside(path) == {FIRST: damaged}
    assert disk.read(path) == {"version": 1, "values": values}
    assert opened(tmp_path) == ((), 0.3)
    path.write_bytes(damaged)
    opened(tmp_path)
    path.unlink()
    save("mix.volume", 0.4)
    assert disk.read(path) == {"version": 1, "values": {"mix.volume": 0.4}}
    assert beside(path) == {FIRST: damaged}


def test_a_save_that_fails_keeps_its_choice_and_the_file_put_there_next_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = planted(tmp_path, CUT)
    opened(tmp_path)
    outside = Outside(path, monkeypatch)
    outside.reads = True
    with pytest.raises(PermissionError, match="Permission denied"):
        save("mix.volume", 0.3)
    assert len(outside.waits) == WAITS
    outside.reads = False
    assert (path.read_bytes(), beside(path)) == (CUT, {})
    with monkeypatch.context() as patch:
        patch.setattr(os, "link", Mock(side_effect=OSError(95, "Not supported")))
        full = OSError(28, "No space left on device")
        for fsyncs, kept in (([full, None], {}), ([None, full], {FIRST: CUT})):
            outside.fsync.side_effect = fsyncs
            with pytest.raises(OSError, match="No space left"):
                save("mix.volume", 0.3)
            assert (path.read_bytes(), beside(path)) == (CUT, kept)

    def repaired(refused: bool, _: int) -> None:
        path.write_bytes(WHOLE)
        outside.reads = refused

    for refused, why in ((False, "changed as it was saved"), (True, "denied")):
        path.write_bytes(CUT)
        outside.fsync.side_effect = partial(repaired, refused)
        with pytest.raises(PermissionError, match=why):
            save("mix.volume", 0.3)
        outside.reads = False
        assert path.read_bytes() == WHOLE
    outside.fsync.side_effect = None
    save("autoplay.on", False)

    assert beside(path) == {FIRST: CUT, "settings.unopened-2.json": WHOLE}
    values = {**CHOSEN, "mix.volume": 0.3, "autoplay.on": False}
    assert disk.read(path) == {"version": 1, "values": values, "later": 7}


def test_a_file_refused_as_the_app_opens_is_waited_for_once_and_goes_only_once_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = planted(tmp_path, WHOLE)
    outside = Outside(path, monkeypatch)
    outside.holds(True)
    outside.at[WAITS] = lambda: outside.holds(False)
    assert opened(tmp_path) == ((), 0.2)
    outside.holds(True)
    assert opened(tmp_path) == (MARKED, MixState().volume)
    outside.swaps = False
    with pytest.raises(PermissionError, match="Permission denied"):
        save("mix.volume", 0.3)
    assert len(outside.waits) == 2 * WAITS
    outside.holds(False)
    assert (path.read_bytes(), beside(path)) == (WHOLE, {})
    save("devices.chosen_headphones", "default")
    outside.reads = True
    save("autoplay.on", False)
    outside.holds(True)
    outside.at[3 * WAITS] = lambda: outside.holds(False)
    save("mix.volume", 0.4)
    assert len(outside.waits) == 3 * WAITS

    values = {**CHOSEN, "mix.volume": 0.3, "devices.chosen_headphones": "default"}
    kept = beside(path)
    assert (len(kept), kept[FIRST]) == (2, WHOLE)
    second = disk.parsed(kept["settings.unopened-2.json"])
    assert second == {"version": 1, "values": values, "later": 7}


def test_the_page_names_the_file_and_its_copy_as_the_storage_does() -> None:
    texts = tomllib.loads((PIECE / "texts.toml").read_text("utf-8"))
    piece = (PIECE / "piece.js").read_text("utf-8")

    assert f'"{run.FILE}"' in piece
    assert '[SETTINGS_FILE]: "shelf.settings_unread"' in piece
    said = texts["shelf.settings_unread"].values()
    assert [run.BESIDE in each for each in said] == [True, True]
