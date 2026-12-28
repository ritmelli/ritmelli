import json
import os
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from ritmelli.features.library.state import DownloadAsked
from ritmelli.kernel import Event, State
from ritmelli.storage import disk
from ritmelli.storage.effects import AudioFile, AudioReleased, DeleteAudio, SaveShelf
from ritmelli.storage.shelf import run
from ritmelli.storage.shelf.downloaded_again_test import SONG, files, plays
from ritmelli.storage.shelf.file import STARTS
from ritmelli.storage.shelf.waiting_test import deleted, refused, unheard

VIDEO = DownloadAsked(f"youtube:{SONG.id}", "T")
LINK = DownloadAsked(f"youtube:https://www.youtube.com/live/{SONG.id}", "T")
WEBM = AudioFile(SONG.id, f"{SONG.id}.webm")
BACK = SaveShelf((SONG,), (WEBM,), ended=(VIDEO.ref,))
LIVE = SaveShelf((SONG,), (WEBM,), ended=(LINK.ref,))
IN_USE = DeleteAudio(SONG.id, in_use=True)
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
    for starts in (0, 1, 2):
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
    bad: Any = ["loose", {}, *({**good, e: None} for e in ("ref", "label", "starts"))]
    file = tmp_path / "library" / "shelf.json"
    shelf: dict[str, Any] = {"version": 1, "records": [], "imported": []}
    disk.write(file, {**shelf, "downloads": 7})
    assert (run.opened(tmp_path, State())[1], run.left()) == ((), ())
    disk.write(file, {**shelf, "downloads": [*bad, good]})
    assert opened(tmp_path) == (DownloadAsked("youtube:a", "A"),)
    save()
    assert held(tmp_path) == [{**good, "starts": 2}]


@pytest.mark.parametrize("replaced", [False, True])
def test_a_download_removes_only_the_original(tmp_path: Path, replaced: bool) -> None:
    old = deleted(tmp_path, SONG.id) / WEBM.name
    run.delete_audio(IN_USE, unheard)
    save(VIDEO, LINK)
    run.audio_released(AudioReleased(str(old)), unheard)
    other = old.with_suffix(".m4a")
    other.write_bytes(b"audio")
    saved = SaveShelf((SONG,), (AudioFile(SONG.id, other.name),), ended=(LINK.ref,))
    run.save_shelf(saved, unheard)
    assert old.read_text("utf-8") == SONG.id

    def swap(path: Path, target: Path) -> None:
        assert target.parent.parent == old.parent
        if replaced:
            disk.write_bytes(path, b"replacement")
        os.rename(path, target)

    with patch.object(Path, "rename", swap):
        run.save_shelf(BACK, unheard)
    assert (len(files(tmp_path)), plays()) == (2 if replaced else 1, "audio")
    for _ in range(2):
        run.save_shelf(SaveShelf((SONG,), asked=(LINK,)), unheard)
        if not replaced:
            old.write_bytes(b"extra")
        run.save_shelf(LIVE, unheard)
        assert (opened(tmp_path), plays()) == ((), "audio")
        assert old.read_bytes() == b"replacement" if replaced else not old.exists()


@pytest.mark.parametrize("refuse", [False, True])
def test_a_second_delete_keeps_a_replacement(tmp_path: Path, refuse: bool) -> None:
    opened(tmp_path)
    save(VIDEO, LINK)
    old = tmp_path / "library" / WEBM.name
    old.write_bytes(b"original")
    run.save_shelf(LIVE, unheard)
    save()
    run.delete_audio(IN_USE, unheard)
    disk.write_bytes(old, b"replacement")
    if refuse:
        refused(BACK)
    else:
        run.save_shelf(BACK, unheard)
    save()
    run.delete_audio(IN_USE, unheard)
    assert (run.delete_waiting(), opened(tmp_path)) == ((), ())
    assert old.read_bytes() == b"replacement"
