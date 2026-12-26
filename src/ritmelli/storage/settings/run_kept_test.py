import os
from pathlib import Path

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
    for each in outside:
        each.reads = False

    assert [each.waits for each in outside] == [[], []]
    assert beside(path) == {FIRST: b"cut", "settings.unopened-2.json": b"cut again"}
    values = {**CHOSEN, "mix.volume": 0.4}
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
