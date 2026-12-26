import os
from functools import partial
from pathlib import Path
from unittest.mock import Mock

import pytest

from ritmelli.storage import disk
from ritmelli.storage.disk_rewrite_test import Outside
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
    path.write_bytes(b"no link")
    monkeypatch.setattr(os, "link", Mock(side_effect=OSError(95, "Not supported")))
    clock = outside[-1]

    def slow(_: int) -> None:
        clock.now += 1.2

    clock.fsync.side_effect = slow
    save("mix.volume", 0.5)
    for each in outside:
        each.reads = False

    assert clock.waits == []
    names = [f"settings.unopened-{n}.json" for n in range(1, 4)]
    kept = (b"cut", b"cut again", b"no link")
    assert beside(path) == dict(zip(names, kept, strict=True))
    values = {**CHOSEN, "mix.volume": 0.5}
    assert disk.read(path) == {"version": 1, "values": values, "later": 7}


def test_a_refused_save_leaves_no_copy_of_the_file_of_the_run_and_a_held_copy_serves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = opened(tmp_path)
    outside = Outside(path, monkeypatch)
    outside.swaps = True
    with pytest.raises(PermissionError):
        save("mix.volume", 0.4)
    outside.swaps = False
    save("mix.volume", 0.5)
    assert beside(path) == {}

    path.write_bytes(b"cut")
    save("mix.volume", 0.6)
    path.write_bytes(b"cut")
    Outside(path.with_name(FIRST), monkeypatch).swaps = True
    save("mix.volume", 0.7)
    assert beside(path) == {FIRST: b"cut"}


def test_a_slow_disk_or_a_refused_read_loses_no_choice_and_what_changed_is_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = opened(tmp_path)
    outside = Outside(path, monkeypatch)
    theirs = whole({"mix.volume": 0.9})
    rows = (
        (0.3, 80, False, b""),
        (0.98, 5, False, b""),
        (1.2, 5, False, b""),
        (0.1, 0, True, b""),
        (1.2, 0, True, b""),
        (1.2, 0, False, theirs),
    )

    def written(cost: float, waits: int, data: bytes, _: int) -> None:
        outside.now += cost
        outside.holds(waits > 0)
        if data:
            path.write_bytes(data)

    for n, (cost, waits, refused, data) in enumerate(rows):
        assert beside(path) == {}
        outside.now, outside.reads = 0.0, refused
        outside.at[len(outside.waits) + waits] = lambda: outside.holds(False)
        outside.fsync.side_effect = partial(written, cost, waits, data)
        save("mix.volume", n / 10)
        values = {**CHOSEN, "mix.volume": n / 10}
        assert disk.read(path) == {"version": 1, "values": values, "later": 7}
        assert outside.now == pytest.approx(cost + waits * disk.STEP)

    assert (beside(path), outside.fsync.call_count) == ({FIRST: theirs}, len(rows))
