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
    path, vol, at, got = io.path, "mix.volume", io.path.parent.parent, list[object]()
    on, off, nil = {"autoplay.on": True}, {"autoplay.on": False}, dict[str, Json]()
    pre = ((on, on, "written"), (on, on, "pending"), (off, off, vol))
    ab = ((a, b, s) for a, b in ((off, on), (off, nil), (on, off)) for s in ("", vol))
    for base, new, op in (seq := (*pre, *ab, *((OFF, b, "") for b in (ON, nil, OFF)))):
        disk.write(path.with_name("config.json"), {"auto": False} if base == on else {})
        path.write_bytes(whole({vol: 0.4}))
        run.opened(at, SLICES, State())
        top, v = {"other": 2} if base == OFF else {}, 0.34 if op == vol else 0.35
        first = whole({vol: 0.35, **base}, **(dict(top, more=1) if top else {}))
        put = partial(io.write, first, False, 0)
        io.fsync.side_effect = put if op == "pending" else put(0)
        choose(vol, 0.5 if op == vol else 0.35)
        if op:
            path.write_bytes(whole({vol: v, **(base if op == vol else off)}))
            if base == new == off:
                io.held, io.at[io.waits + 1] = True, partial(path.write_bytes, b"{")
            io.fsync.side_effect = None if io.held else FULL
            choose(vol, 0.3, True, fail=REFUSED if io.held else FULL)
        io.held, io.fsync.side_effect = False, [None, FULL, FULL, FULL]
        disk.write_bytes(path, whole({vol: v, **new}, **top))
        failures = ((0.25, (True,)), (0.35, (False,)), (0.3, (True,))) if top else ()
        for level, turns in ((0.28, ()),) if base == new == on else failures:
            choose(vol, level, *turns, fail=FULL)
        io.fsync.side_effect, io.denied = None, path
        choose(vol, 0.25, *((False,) if op or top else ()))
        io.denied, kept, s = None, new if new == base else {}, run.memory[0]
        assert disk.read(path) == {"version": 1, "values": {**kept, vol: 0.25}, **top}
        choose(vol, 0.2)
        got.append((s.retry_size, run.opened(at, SLICES, State())[0][AutoplayState].on))
    assert got == [(None, new not in (off, OFF)) for _, new, _ in seq]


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
    old, tmp, on, src = path.with_name("config.json"), root / "b", whole(ON), root / "a"

    def restore(_: int) -> None:
        io.replace(tmp, path)

    for last, refuse, op, denied, end in (
        *((off, False, op, d, ON) for op in ("retry", "mtime") for d in (None, path)),
        *((off, False, op, None, ON) for op in ("replace", "during")),
        *((off, False, op, d, OFF) for op, d in (("back", path), ("keep", None))),
        (on, False, "bytes", None, OFF),
        *((b, False, "", d, OFF) for b, d in ((off, path), (off, None), (None, None))),
        *((b, b == off, "", None, ON) for b in (off, off.decode().encode("utf-16"))),
        *((off, False, s, path, {}) for s in ("size", "copy")),
        *((off, False, s, None, OFF) for s in ("copy", "restore")),
        (whole({}), False, "", None, {}),
    ):
        cut, retry = op in ("size", "copy", "restore"), op in ("retry", "back", "keep")
        old.write_text("{}" if cut else '{"auto":false}')
        io.fsync.side_effect = partial(io.write, last or path.replace(tmp), refuse, 0)
        path.write_bytes(whole(start := OFF if cut else ON))
        middle = ON if op == "restore" else OFF if cut or op == "during" else end
        for n, got in enumerate((start, middle, end)):
            choose("mix.volume", 0.2, *((False,) if n == 1 and retry else ()))
            io.denied = io.fsync.side_effect = None
            assert disk.read(path) == {**HEADER, "values": CHOSEN | got}
            if n == 0 and op:
                info, data = path.stat(), path.read_bytes()
                new = path if op in ("mtime", "bytes", "size") else src
                new.write_bytes(off if op in ("bytes", "keep") else data)
                stamp = info.st_mtime_ns + 2_000_000_000 * (op in ("mtime", "size"))
                os.utime(new, ns=(stamp, stamp))
                assert ((now := new.stat()).st_ino != info.st_ino) == (new != path)
                assert (now.st_size, now.st_mtime_ns) == (info.st_size, stamp)
                if new != path and op != "during":
                    path.replace(tmp)
                    new.replace(path)
                if cut:
                    src.write_bytes(on)
                if op == "restore":
                    path.write_bytes(on)
                    io.fsync.side_effect = restore
                    io.until, io.at[1] = disk.STEP, partial(io.write, src, True, 0, 0)
                elif cut or op == "during":
                    io.fsync.side_effect = partial(io.write, src, True, 0)
            io.denied = denied if n == 0 else None
            if n == 0 and retry:
                io.fsync.side_effect = [FULL, None]
                choose("mix.volume", 0.25, True, fail=FULL)
                io.denied = tmp.replace(path) if op == "back" else path
        with patch.object(run, "memory", []):
            auto = end == ON or (cut and not end)
            assert run.opened(root, SLICES, State())[0][AutoplayState].on == auto
    check_retries(io, off)


def check_retries(io: Disk, off: bytes) -> None:
    path, io.now, io.waits = io.path, 0.0, 0
    io.until, io.at[1] = 2 * disk.STEP, partial(path.write_bytes, off)
    io.at[2] = partial(path.write_bytes, b"{")
    choose("mix.volume", 0.2)
    io.fsync.side_effect, io.at[3] = FULL, partial(setattr, io, "denied", None)
    choose("mix.volume", 0.3, True, fail=FULL)
    io.fsync.side_effect, io.denied, io.until = None, path, 3 * disk.STEP
    choose("mix.volume", 0.2, False)
    choose("mix.volume", 0.2)
    assert (io.waits, disk.read(path)) == (3, {**HEADER, "values": CHOSEN | OFF})
    info = path.stat()
    os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns + 2_000_000_000))
    io.denied, io.until = path, io.now + 0.985
    with patch.object(run, "loads", wraps=run.loads) as parsed:
        choose("mix.volume", 0.2)
    assert (io.waits, parsed.call_count) == (102, 2)
    io.denied = None
    assert disk.read(path) == {**HEADER, "values": CHOSEN | OFF}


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
