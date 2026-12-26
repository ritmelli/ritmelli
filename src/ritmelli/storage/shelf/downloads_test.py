import json
from pathlib import Path
from typing import Any

from ritmelli.features.library.state import DownloadAsked
from ritmelli.kernel import Event, State
from ritmelli.storage import disk
from ritmelli.storage.effects import SaveShelf
from ritmelli.storage.shelf import run
from ritmelli.storage.shelf.file import STARTS

ASKED = (DownloadAsked("b", "B"), DownloadAsked("c", "C"), DownloadAsked("a", "A"))


def save(*asked: DownloadAsked) -> None:
    run.save_shelf(SaveShelf((), asked=asked), list[Event]().append)


def opened(folder: Path, /) -> tuple[DownloadAsked, ...]:
    run.opened(folder, State())
    return run.left()


def rows(starts: float, *downloads: DownloadAsked) -> list[dict[str, Any]]:
    return [{"ref": e.ref, "label": e.label, "starts": starts} for e in downloads]


def held(folder: Path, /) -> Any:
    return json.loads((folder / "library" / "shelf.json").read_bytes())["downloads"]


def test_each_download_comes_back_in_order_at_each_start_until_its_starts_run_out(
    tmp_path: Path,
) -> None:
    assert opened(tmp_path) == ()
    for each in ASKED:
        save(each)
    for starts in range(int(STARTS)):
        save()
        assert held(tmp_path) == rows(starts, *ASKED)
        assert opened(tmp_path) == ASKED
    again = DownloadAsked(ASKED[1].ref, "Asked again")
    save(again)
    kept = [*rows(STARTS, ASKED[0]), *rows(0, again), *rows(STARTS, *ASKED[2:])]
    assert held(tmp_path) == kept
    assert opened(tmp_path) == (again,)


def test_a_row_of_another_shape_is_left_out_and_the_shelf_opens(tmp_path: Path) -> None:
    good: Any = {"ref": "youtube:a", "label": "A", "starts": 1, "mood": "calm"}
    bad: Any = ["loose", {}, {**good, "ref": 7}, {**good, "starts": None}]
    bad.append({**good, "ref": "youtube:b", "label": None})
    file = tmp_path / "library" / "shelf.json"
    shelf: dict[str, Any] = {"version": 1, "records": [], "imported": []}
    disk.write(file, {**shelf, "downloads": 7})
    assert (run.opened(tmp_path, State())[1], run.left()) == ((), ())
    disk.write(file, {**shelf, "downloads": [*bad, good]})
    assert opened(tmp_path) == (DownloadAsked("youtube:a", "A"),)
    save()
    assert held(tmp_path) == [{**good, "starts": 2}]
