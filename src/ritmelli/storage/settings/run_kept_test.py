import os
from functools import partial
from pathlib import Path
from unittest.mock import Mock

import pytest

from ritmelli.storage import disk
from ritmelli.storage.disk_before_test import Outside
from ritmelli.storage.settings.run_joined_test import CHOSEN, opened, save, whole

FIRST = "settings.unopened-1.json"


def beside(path: Path, /) -> dict[str, bytes]:
    others = (each for each in path.parent.iterdir() if each != path)
    return {each.name: each.read_bytes() for each in others}


def test_each_file_the_run_did_not_open_is_kept_byte_for_byte_and_every_choice_saved(
    tmp_path: Path,
) -> None:
    path = opened(tmp_path)
    newer = whole({"mix.volume": 0.9}, version=2)
    strange = [b"{\n", b"{\n ", b"", newer, b"{\n"]
    for n, data in enumerate(strange):
        path.write_bytes(data)
        save("mix.volume", n / 10)
        values = {**CHOSEN, "mix.volume": n / 10}
        assert disk.read(path) == {"version": 1, "values": values, "later": 7}

    save("mix.volume", 0.9)
    names = [f"settings.unopened-{n}.json" for n in range(1, 5)]
    assert beside(path) == dict(zip(names, strange, strict=False))


def test_a_file_no_one_can_read_is_kept_once_and_saved_over_with_no_wait(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = opened(tmp_path)
    first = path.with_name(FIRST)
    path.write_bytes(b"cut")
    os.link(path, first)
    outside = [Outside(each, monkeypatch) for each in (path, first)]
    for each in outside:
        each.reads = True
    save("mix.volume", 0.3)
    path.write_bytes(b"cut again")
    save("mix.volume", 0.4)
    for each in outside:
        each.reads = False

    assert outside[-1].waits == []
    second = "settings.unopened-2.json"
    assert beside(path) == {FIRST: b"cut", second: b"cut again"}
    values = {**CHOSEN, "mix.volume": 0.4}
    assert disk.read(path) == {"version": 1, "values": values, "later": 7}


def test_a_refused_save_leaves_no_copy_of_the_file_of_the_run_and_a_held_copy_serves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = opened(tmp_path)
    outside = Outside(path, monkeypatch)
    outside.holds(True)
    with pytest.raises(PermissionError):
        save("mix.volume", 0.4)
    outside.holds(False)
    save("mix.volume", 0.5)
    assert beside(path) == {}

    copy = Outside(path.with_name(FIRST), monkeypatch)
    for reads, swaps in ((True, False), (False, True)):
        copy.reads, copy.swaps = reads, swaps
        path.write_bytes(b"cut")
        save("mix.volume", 0.6)
        copy.reads = False
        assert (beside(path), copy.waits) == ({FIRST: b"cut"}, [])


def test_with_no_links_the_choice_goes_first_and_then_a_copy_of_what_was_read_last(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path, kept = opened(tmp_path), dict[str, bytes]()
    outside = Outside(path, monkeypatch)
    monkeypatch.setattr(os, "link", Mock(side_effect=OSError(95, "Not supported")))

    def written(last: bytes, refused: bool, full: bool, _: int) -> None:
        if [*path.parent.glob("settings.json.*.tmp")]:
            path.write_bytes(last)
            outside.reads = refused
        elif full:
            raise OSError(28, "No space left on device")

    second, third = "settings.unopened-2.json", "settings.unopened-3.json"
    rows = (
        (False, b"cut", False, True, None),
        (False, b"cut", False, False, FIRST),
        (False, b"cut again", False, False, second),
        (True, b"cut last", False, False, third),
        (True, b"never read", True, False, None),
    )
    for n, (first, last, refused, full, name) in enumerate(rows):
        path.write_bytes(b"cut")
        outside.reads = first
        outside.fsync.side_effect = partial(written, last, refused, full)
        save("mix.volume", n / 10)
        outside.reads = False
        kept |= {name: last} if name else {}
        assert beside(path) == kept
        values = {**CHOSEN, "mix.volume": n / 10}
        assert disk.read(path) == {"version": 1, "values": values, "later": 7}

    assert outside.waits == []
