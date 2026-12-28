import json
import os
import tempfile
from functools import partial
from pathlib import Path
from unittest.mock import DEFAULT, Mock, patch

import pytest

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.mix.state import MixState
from ritmelli.kernel import State
from ritmelli.kernel.codec import Json
from ritmelli.storage import disk
from ritmelli.storage.saves_test import FULL, REFUSED, SETTINGS, Disk, choose
from ritmelli.storage.settings import run
from ritmelli.storage.settings.run_test import SLICES

CHOSEN: dict[str, Json] = {"mix.volume": 0.2, "voice.used": ""}
HEADER = {"version": 1, "later": 7}
ON: dict[str, Json] = {"autoplay.on": True, "mix.monitor": False}
OFF: dict[str, Json] = {"autoplay.on": False, "mix.monitor": True}


def whole[T: Json](values: dict[str, T], /, **other: Json) -> bytes:
    return json.dumps({"version": 1, "values": values, **other}, indent=1).encode()


@pytest.fixture
def io(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Disk:
    disk.write_bytes(path := tmp_path / SETTINGS, whole(CHOSEN, later=7))
    disk.write(path.with_name("config.json"), {"volume_auto": False, "auto": True})
    run.opened(tmp_path, SLICES, State())
    return Disk(path, monkeypatch)


def test_a_whole_file_put_there_meanwhile_gives_what_the_run_lacks(io: Disk) -> None:
    (path := io.path).write_bytes(whole({"mix.volume": 0.9, **OFF}, later=8, more=1))
    choose("voice.used", (values := {**CHOSEN, "voice.used": "deep"})["voice.used"])
    assert disk.read(path) == {**HEADER, "values": values | OFF, "more": 1}
    path.write_bytes(whole(ON, other=2))
    choose("mix.volume", 0.2)
    assert disk.read(path) == {**HEADER, "values": values | ON, "other": 2}
    for raw in (None, b"{\n", b'{"version":1,"x":1}', whole(OFF, version=2)):
        path.unlink() if raw is None else path.write_bytes(raw)
        choose("mix.volume", 0.2)
        assert disk.read(path) == {**HEADER, "values": values}


def test_failed_saves_use_the_last_readable_values(io: Disk, tmp_path: Path) -> None:
    (path := io.path).write_bytes(whole({**OFF, "mix.auto_level": "bad"}))
    choose("mix.volume", 0.4)
    old, io.fsync.side_effect = path.with_name("config.json"), FULL
    (pedal := path.with_name("pedal_voz.json")).write_text("{")
    for name, saved in (("autoplay.on", False), ("mix.auto_level", True)):
        for value, turns in ((saved, ()), (not saved, (True,)), (saved, (False,))):
            choose(name, value, *turns, fail=FULL)
    path.write_bytes(whole({"mix.volume": 0.4}))
    for first in (None, old, path):
        run.opened(tmp_path, SLICES, State())
        old.write_text('{"auto":false}')
        io.denied = first
        choose("autoplay.on", True, True, fail=FULL)
        io.denied = old
        choose("mix.volume", 0.25, fail=FULL)
        choose("mix.volume", 0.4, fail=FULL)
        io.denied = None
    old.unlink()
    choose("autoplay.on", True, False, fail=FULL)
    pedal.write_text('{"voz":"high"}')
    choose("voice.pedal_voice", "high", fail=FULL)
    run.opened(tmp_path, SLICES, State())
    io.denied = pedal
    choose("voice.pedal_voice", "deep", True, fail=FULL)
    choose("voice.pedal_voice", "high", False, fail=FULL)
    path.write_bytes(whole({"mix.volume": 0.4, **OFF}))
    choose("mix.volume", 0.25, True, fail=FULL)
    io.denied = path
    with patch.object(disk, "contents", return_value=disk.Unreadable("refused")):
        choose("mix.volume", 0.4, False, fail=FULL)
    choose("autoplay.on", False, fail=FULL)


def test_failed_saves_after_an_edit(io: Disk) -> None:
    path, vol, root, states = io.path, "mix.volume", io.path.parent.parent, list[bool]()
    on, off, gone = {"autoplay.on": True}, {"autoplay.on": False}, dict[str, Json]()
    before = ((on, on, "written"), (on, on, "pending"), (off, on, "volume"))
    edits = ((off, on), (off, gone), (OFF, ON), (OFF, gone), (OFF, OFF))
    for base, edit, step in (*before, *((a, b, "") for a, b in edits)):
        disk.write(path.with_name("config.json"), {"auto": False} if base == on else {})
        path.write_bytes(whole({vol: 0.4}))
        run.opened(root, SLICES, State())
        top, v = {"other": 2} if base == OFF else {}, 0.34 if step == "volume" else 0.35
        first = whole({vol: 0.35, **base}, **(dict(top, more=1) if top else {}))
        put = partial(io.write, first, False, 0)
        io.fsync.side_effect = put if step == "pending" else put(0)
        choose(vol, 0.35)
        io.fsync.side_effect = [FULL, None, FULL] if step else [None, FULL, FULL, FULL]
        if step:
            path.write_bytes(whole({vol: v, **off}))
            choose(vol, 0.3, True, fail=FULL)
        disk.write_bytes(path, whole({vol: v, **edit}, **top))
        failures = ((0.25, (True,)), (0.35, (False,)), (0.3, (True,))) if top else ()
        for level, turns in ((0.28, ()),) if base == on else failures:
            choose(vol, level, *turns, fail=FULL)
        io.fsync.side_effect, io.denied = None, path
        choose(vol, 0.25, *((False,) if step or top else ()))
        io.denied, kept = None, edit if edit == base else {}
        assert disk.read(path) == {"version": 1, "values": {**kept, vol: 0.25}, **top}
        choose(vol, 0.2)
        states.append(run.opened(root, SLICES, State())[0][AutoplayState].on)
    assert states == [True] * 7 + [False]


def test_edits_while_waiting(io: Disk) -> None:
    path, vol, old, io.held = io.path, CHOSEN, io.path.with_suffix(".old"), True
    with patch.object(disk, "contents", return_value=disk.Unreadable("refused")):
        choose("mix.volume", 0.2, fail=REFUSED)
    path.write_bytes(whole(vol | OFF))
    choose("mix.volume", 0.25, True, fail=REFUSED)
    assert run.memory[0].theirs == ({}, {})
    io.at[io.waits + 1] = lambda: (path.replace(old), path.write_bytes(whole(vol)))
    choose("mix.volume", 0.2, False, fail=REFUSED)
    io.replace(old, path)
    io.at[io.waits + 1] = lambda: (path.replace(old), path.write_bytes(whole(vol | ON)))
    choose("autoplay.on", False, True, fail=REFUSED)
    io.fsync.side_effect = FULL
    choose("autoplay.on", False, fail=FULL)
    io.replace(old, path)
    choose("autoplay.on", False, False, fail=FULL)
    path.with_name("config.json").write_text('{"auto":false,"volume_auto":false}')
    path.write_bytes(whole(vol))
    choose("autoplay.on", False, fail=FULL)
    choose("autoplay.on", True, True, fail=FULL)
    path.unlink()
    choose("mix.volume", MixState().volume, fail=FULL)
    choose("autoplay.on", False, False, fail=FULL)
    choose("mix.auto_level", False, fail=FULL)


def test_a_change_made_during_a_save_goes_in_with_the_next_one(io: Disk) -> None:
    path, root, off = io.path, io.path.parent.parent, whole(CHOSEN | OFF, later=7)
    path.with_name("config.json").write_text('{"auto":false}')
    for last, refused, op, denied, end in (
        *((off, False, op, d, ON) for op in ("retry", "mtime") for d in (None, path)),
        *((off, False, op, None, ON) for op in ("replace", "during")),
        (off, False, "back", path, OFF),
        (off, False, "keep", None, OFF),
        (whole(ON), False, "bytes", None, OFF),
        *((off, False, None, deny, OFF) for deny in (None, path)),
        (None, False, None, None, OFF),
        (off, True, None, None, ON),
        (off.decode().encode("utf-16"), False, None, None, ON),
        (whole({}), False, None, None, {}),
    ):
        src, retry = last or path.replace(root / "old"), op in ("retry", "back", "keep")
        io.fsync.side_effect = partial(io.write, src, refused, 0)
        path.write_bytes(whole(ON))
        for n, theirs in enumerate((ON, OFF if op == "during" else end, end)):
            choose("mix.volume", 0.2, *((False,) if n == 1 and retry else ()))
            io.denied = io.fsync.side_effect = None
            assert disk.read(path) == {**HEADER, "values": CHOSEN | theirs}
            if n == 0 and op:
                info = path.stat()
                new = path if op in ("mtime", "bytes") else root / "new"
                new.write_bytes(off if op in ("bytes", "keep") else path.read_bytes())
                stamp = info.st_mtime_ns + (2_000_000_000 if op == "mtime" else 0)
                os.utime(new, ns=(stamp, stamp))
                assert ((now := new.stat()).st_ino != info.st_ino) == (new != path)
                assert (now.st_size, now.st_mtime_ns) == (info.st_size, stamp)
                if op == "during":
                    io.fsync.side_effect = partial(io.write, new, True, 0)
                elif new != path:
                    path.replace(root / "old")
                    new.replace(path)
            io.denied = denied if n == 0 else None
            if n == 0 and retry:
                io.fsync.side_effect = [FULL, None]
                choose("mix.volume", 0.25, True, fail=FULL)
                io.denied = path
                if op == "back":
                    (root / "old").replace(path)
        with patch.object(run, "memory", []):
            assert run.opened(root, SLICES, State())[0][AutoplayState].on == (end == ON)
    io.until, io.at[1] = 2 * disk.STEP, partial(path.write_bytes, off)
    io.at[2] = partial(path.write_bytes, b"{")
    choose("mix.volume", 0.2)
    io.fsync.side_effect, io.at[3] = FULL, partial(setattr, io, "denied", None)
    choose("mix.volume", 0.3, True, fail=FULL)
    io.fsync.side_effect, io.denied, io.until = None, path, 3 * disk.STEP
    choose("mix.volume", 0.2, False)
    choose("mix.volume", 0.2)
    assert (io.waits, disk.read(path)) == (3, {**HEADER, "values": CHOSEN | OFF})


def test_all_swap_attempts(io: Disk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tempfile, "mkstemp", create := Mock(wraps=tempfile.mkstemp))
    monkeypatch.setattr(Path, "unlink", Mock(side_effect=REFUSED))
    same, spaced, theirs = (whole(CHOSEN), whole(CHOSEN) + b"\n", whole({"other.a": 1}))
    rows = (
        (0.00012, 0.009, 0.995, same, None),
        *((r, 0.009, t, spaced, None) for r, t in ((0.0, 0.0), (0.002, 0.998))),
        *((0.0, w, t, same, None) for w, t in ((0.3, 1.1), (0.98, 1.03), (1.2, 1.25))),
        *((0.0, 1.2, 0.0, data, p) for data, p in ((same, io.path), (theirs, None))),
    )
    for n, (read, write, until, data, refused) in enumerate(rows):
        create.side_effect = [DEFAULT, FULL]
        io.now, io.slow, io.until, io.denied = 0.0, read, until, refused
        io.fsync.side_effect = partial(io.write, data, False, write)
        choose(name := "mix.volume", v := n / 10)
        assert disk.read(io.path) == {**HEADER, "values": CHOSEN | {name: v}}
    assert io.fsync.call_count == len(rows)
