import os
from pathlib import Path

import pytest

from ritmelli.storage import disk
from ritmelli.storage.disk_rewrite_test import REFUSED, Outside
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


def test_a_file_no_one_can_read_any_more_is_kept_and_saved_over_with_no_wait(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = opened(tmp_path)
    path.write_bytes(b"cut")
    outside = Outside(path, monkeypatch)
    outside.reads = True
    save("mix.volume", 0.4)
    outside.reads = False

    assert (outside.waits, beside(path)) == ([], {FIRST: b"cut"})
    values = {**CHOSEN, "mix.volume": 0.4}
    assert disk.read(path) == {"version": 1, "values": values, "later": 7}


def test_a_failed_swap_still_owes_the_copy_and_one_that_is_there_already_serves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = opened(tmp_path)
    path.write_bytes(b"cut")
    replace = os.replace

    def refused(source: Path, target: Path) -> None:
        if target != source:
            raise OSError(28, "No space left on device")

    with monkeypatch.context() as patched:
        patched.setattr(os, "replace", refused)
        with pytest.raises(OSError, match="No space left"):
            save("mix.volume", 0.4)
    assert (path.read_bytes(), beside(path)) == (b"cut", {FIRST: b"cut"})

    def held(source: Path, target: Path) -> None:
        if target.name == FIRST:
            raise REFUSED
        replace(source, target)

    monkeypatch.setattr(os, "replace", held)
    save("autoplay.on", False)
    theirs = whole({"mix.volume": 0.9})
    path.write_bytes(theirs)
    save("devices.chosen_mic", "Desk mic")

    assert beside(path) == {FIRST: b"cut", "settings.unopened-2.json": theirs}
    values = {"mix.volume": 0.4, "devices.chosen_mic": "Desk mic", "autoplay.on": False}
    assert disk.read(path) == {"version": 1, "values": values, "later": 7}
