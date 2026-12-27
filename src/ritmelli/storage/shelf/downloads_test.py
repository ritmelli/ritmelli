import errno
import json
from pathlib import Path
from typing import Any

import pytest

from ritmelli.features.library.state import DownloadAsked
from ritmelli.kernel import Event, State
from ritmelli.kernel.codec import Json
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
    shelf = json.loads((folder / "library" / "shelf.json").read_bytes())
    return shelf.get("downloads", [])


def no_room(_path: Path, _data: Json, /) -> None:
    raise OSError(errno.ENOSPC, "No space left on device")


def test_each_download_comes_back_in_order_at_each_start_until_its_starts_run_out(
    tmp_path: Path,
) -> None:
    assert opened(tmp_path) == ()
    for each in ASKED:
        save(each)
    for starts in (0, 1, 2):
        assert opened(tmp_path) == ASKED
        assert held(tmp_path) == rows(starts, *ASKED)
        run.count_start()
    again = DownloadAsked(ASKED[1].ref, "Asked again")
    save(again)
    kept = [*rows(STARTS, ASKED[0]), *rows(0, again), *rows(STARTS, *ASKED[2:])]
    assert held(tmp_path) == kept
    assert opened(tmp_path) == (again,)


def test_a_start_whose_write_failed_is_not_counted_by_the_next_save_either(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened(tmp_path)
    save(*ASKED)
    assert opened(tmp_path) == ASKED
    with monkeypatch.context() as full:
        full.setattr(disk, "write", no_room)
        with pytest.raises(OSError, match="No space"):
            run.count_start()
    save()
    assert held(tmp_path) == rows(0, *ASKED)


def test_a_row_of_another_shape_is_left_out_and_the_shelf_opens(tmp_path: Path) -> None:
    good: Any = {"ref": "youtube:a", "label": "A", "starts": 1, "mood": "calm"}
    bad: Any = ["loose", {}, *({**good, e: None} for e in ("ref", "label", "starts"))]
    file = tmp_path / "library" / "shelf.json"
    record = {"id": "a", "title": "A", "added": "2000", "cue": 7}
    shelf: dict[str, Any] = {"version": 1, "records": [record], "imported": []}
    disk.write(file, {**shelf, "downloads": 7})
    assert (run.opened(tmp_path, State())[1], run.left()) == ((), ())
    disk.write(file, {**shelf, "downloads": [good, *bad]})
    assert opened(tmp_path) == (DownloadAsked("youtube:a", "A"),)
    run.count_start()
    counted = {**shelf, "downloads": [{**good, "starts": 2}]}
    assert json.loads(file.read_bytes()) == counted
    old = {**good, "ref": "youtube:https://www.youtube.com/live/abcdefghijk"}
    video = DownloadAsked("youtube:abcdefghijk", "A")
    disk.write(file, {**shelf, "downloads": [*rows(0, video), old]})
    assert opened(tmp_path) == (video,)
    run.count_start()
    assert held(tmp_path) == [{**old, "ref": video.ref, "starts": 2}]
