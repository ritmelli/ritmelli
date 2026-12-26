import json
from pathlib import Path
from typing import Any

from ritmelli.features.library.state import DownloadAsked
from ritmelli.kernel import Event, State
from ritmelli.storage import disk
from ritmelli.storage.effects import SaveShelf
from ritmelli.storage.shelf import run

LINK = f"https://downloads.example.com/{'a-long-folder/' * 12}Song.mp3?take=2"
ASKED = (
    DownloadAsked("youtube:bbbbbbbbbbb", "Canção"),
    DownloadAsked("youtube:aBcDeFgHiJk", f" {'A Long Name ' * 20}"),
    DownloadAsked(f"youtube:{LINK}", "A Link"),
    DownloadAsked("youtube:AbCdEfGhIjK", "Swapped"),
)


def save(*asked: DownloadAsked) -> None:
    run.save_shelf(SaveShelf((), asked=asked), list[Event]().append)


def opened(folder: Path, /) -> tuple[DownloadAsked, ...]:
    run.opened(folder, State())
    return run.left()


def rows(starts: int, *downloads: DownloadAsked) -> list[dict[str, Any]]:
    return [{"ref": e.ref, "label": e.label, "starts": starts} for e in downloads]


def held(folder: Path, /) -> Any:
    return json.loads((folder / "library" / "shelf.json").read_bytes())["downloads"]


def test_each_download_comes_back_whole_and_in_order_at_three_starts_and_no_more(
    tmp_path: Path,
) -> None:
    assert opened(tmp_path) == ()
    for each in ASKED:
        save(each)
    for starts in (0, 1, 2):
        save()
        assert held(tmp_path) == rows(starts, *ASKED)
        assert opened(tmp_path) == ASKED
    again = DownloadAsked(ASKED[1].ref, "Asked again")
    save(again)
    kept = [*rows(3, ASKED[0]), *rows(0, again), *rows(3, *ASKED[2:])]
    assert held(tmp_path) == kept
    assert opened(tmp_path) == (again,)


def test_a_row_of_another_shape_is_left_out_and_the_shelf_opens(tmp_path: Path) -> None:
    good: Any = {"ref": "youtube:a", "label": "A", "starts": 1, "mood": "calm"}
    bad: Any = ["loose", {}, {**good, "ref": 7}, {**good, "starts": None}]
    bad.append({**good, "ref": "youtube:b", "label": None})
    file = tmp_path / "library" / "shelf.json"
    shelf: dict[str, Any] = {"version": 1, "records": [], "imported": []}
    disk.write(file, {**shelf, "downloads": 7})
    assert opened(tmp_path) == ()
    disk.write(file, {**shelf, "downloads": [*bad, good, good]})
    assert opened(tmp_path) == (DownloadAsked("youtube:a", "A"),)
    save()
    assert held(tmp_path) == [{**good, "starts": 2}]
