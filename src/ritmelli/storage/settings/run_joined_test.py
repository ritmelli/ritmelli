import json
import os
import tempfile
from functools import partial
from pathlib import Path
from unittest.mock import DEFAULT, Mock, patch

import pytest

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.mix.state import MixState
from ritmelli.features.voice.state import VoiceState
from ritmelli.kernel import State
from ritmelli.kernel.codec import Json
from ritmelli.storage import disk
from ritmelli.storage.saves_test import FULL, REFUSED, SETTINGS, Disk, choose
from ritmelli.storage.settings import run

SLICES = (AutoplayState, DevicesState, MixState, VoiceState)
CHOSEN: dict[str, Json] = {"mix.volume": 0.2, "devices.chosen_mic": "Usb mic"}
ON: dict[str, Json] = {"autoplay.on": True, "mix.monitor": False}
OFF: dict[str, Json] = {"autoplay.on": False, "mix.monitor": True}


def whole[T: Json](values: dict[str, T], /, **other: Json) -> bytes:
    return json.dumps({"version": 1, "values": values, **other}, indent=1).encode()


@pytest.fixture
def io(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Disk:
    path = tmp_path / SETTINGS
    disk.write(path.with_name("config.json"), {"volume_auto": False, "auto": True})
    path.write_bytes(whole(CHOSEN, later=7))
    run.opened(tmp_path, SLICES, State())
    return Disk(path, monkeypatch)


def test_a_whole_file_put_there_meanwhile_gives_what_the_run_lacks(io: Disk) -> None:
    path, values = io.path, {**CHOSEN, "devices.chosen_mic": "Lamp mic"}
    path.write_bytes(whole({"mix.volume": 0.9, **OFF}, later=8, more=1))
    choose("devices.chosen_mic", values["devices.chosen_mic"])
    assert disk.read(path) == json.loads(whole(values | OFF, later=7, more=1))
    path.write_bytes(whole(ON, other=2))
    choose("mix.volume", 0.2)
    assert disk.read(path) == json.loads(whole(values | ON, later=7, other=2))
    for raw in (None, whole({}), b"{\n", b'{"version":1,"x":1}', whole(OFF, version=2)):
        path.unlink() if raw is None else path.write_bytes(raw)
        choose("mix.volume", 0.2)
        assert disk.read(path) == json.loads(whole(values, later=7))


def test_failed_saves_use_the_last_readable_values(io: Disk, tmp_path: Path) -> None:
    path, old, io.held = io.path, io.path.with_name("config.json"), True
    path.write_bytes(whole(OFF))
    choose("mix.volume", 0.4, True, fail=REFUSED)
    assert run.memory[0].theirs == ({}, {})
    io.held, after = False, {"mix.volume": 0.4, "devices.chosen_mic": "Desk mic", **ON}
    path.write_bytes(whole(ON))
    choose("devices.chosen_mic", after["devices.chosen_mic"], False)
    assert disk.read(path) == json.loads(whole(after, later=7))
    path.write_bytes(whole({**OFF, "mix.auto_level": "bad"}))
    choose("mix.volume", 0.4)
    pedal, io.fsync.side_effect = path.with_name("pedal_voz.json"), FULL
    pedal.write_text("{")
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
    old.write_text('{"auto":false}')
    pedal.write_text('{"voz":"high"}')
    run.opened(tmp_path, SLICES, State())
    io.denied = pedal
    choose("voice.pedal_voice", "deep", True, fail=FULL)
    choose("voice.pedal_voice", "high", False, fail=FULL)
    path.write_bytes(whole({"mix.volume": 0.4, **OFF}))
    old.unlink()
    choose("mix.volume", 0.25, True, fail=FULL)
    io.denied = path
    choose("mix.volume", 0.4, False, fail=FULL)
    choose("autoplay.on", False, fail=FULL)


def test_failed_saves_after_an_edit(io: Disk, tmp_path: Path) -> None:
    path, vol = io.path, {"mix.volume": 0.35}
    for current, kept in ((ON, {}), ({}, {}), (OFF, OFF), (None, {})):
        path.write_bytes(whole({"mix.volume": 0.4}))
        run.opened(tmp_path, SLICES, State())
        path.write_bytes(whole({"mix.volume": 0.4, **OFF}, other=2, more=1))
        choose("mix.volume", 0.35)
        if current is None:
            break
        path.write_bytes(whole(vol | current, other=2))
        io.fsync.side_effect = FULL
        for volume, unsaved in ((0.25, True), (0.35, False), (0.3, True)):
            choose("mix.volume", volume, unsaved, fail=FULL)
        io.fsync.side_effect, io.denied = None, path
        choose("mix.volume", 0.25, False)
        io.denied = None
        choose("mix.volume", 0.2)
        assert run.opened(tmp_path, SLICES, State())[0][AutoplayState].on == (not kept)
        assert disk.read(path) == json.loads(whole({"mix.volume": 0.2} | kept, other=2))
    old, io.held = path.with_suffix(".old"), True
    choose("mix.volume", 0.25, True, fail=REFUSED)
    io.at[io.waits + 1] = lambda: (path.replace(old), path.write_bytes(whole(vol)))
    choose("mix.volume", 0.35, False, fail=REFUSED)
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
    path.with_name("pedal_voz.json").write_text('{"voz":"high"}')
    choose("voice.pedal_voice", "high", fail=FULL)


def test_a_change_made_during_a_save_goes_in_with_the_next_one(io: Disk) -> None:
    path, root, off = io.path, io.path.parent.parent, whole(CHOSEN | OFF, later=7)
    path.with_name("config.json").write_text('{"auto":false}')
    for last, refused, between, denied, end in (
        *((off, False, op, d, ON) for op in ("retry", "mtime") for d in (None, path)),
        *((off, False, op, None, ON) for op in ("replace", "during")),
        (off, False, "restore", path, OFF),
        (whole(ON), False, "bytes", None, OFF),
        *((off, False, None, deny, OFF) for deny in (None, path)),
        (None, False, None, None, OFF),
        (off, True, None, None, ON),
        (off.decode().encode("utf-16"), False, None, None, ON),
        (whole(CHOSEN), False, None, None, {}),
    ):
        src, retry = last or path.replace(root / "old"), between in ("retry", "restore")
        io.fsync.side_effect = partial(io.write, src, refused, 0)
        path.write_bytes(whole(ON))
        for n, theirs in enumerate((ON, OFF if between == "during" else end, end)):
            choose("mix.volume", 0.2, *((False,) if n == 1 and retry else ()))
            io.denied = io.fsync.side_effect = None
            assert disk.read(path) == json.loads(whole(CHOSEN | theirs, later=7))
            if n == 0 and between:
                info = path.stat()
                new = path if between in ("mtime", "bytes") else path.with_name("new")
                new.write_bytes(off if between == "bytes" else path.read_bytes())
                stamp = info.st_mtime_ns + (2_000_000_000 if between == "mtime" else 0)
                os.utime(new, ns=(stamp, stamp))
                assert ((now := new.stat()).st_ino != info.st_ino) == (new != path)
                assert (now.st_size, now.st_mtime_ns) == (info.st_size, stamp)
                if between == "during":
                    io.fsync.side_effect = partial(io.write, new, True, 0)
                elif new != path:
                    path.replace(root / "old")
                    new.replace(path)
            io.denied = denied if n == 0 else None
            if n == 0 and retry:
                io.fsync.side_effect = [FULL, None]
                choose("mix.volume", 0.25, True, fail=FULL)
                io.denied = path
                if between == "restore":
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
    assert (io.waits, disk.read(path)) == (3, json.loads(off))


def test_all_swap_attempts(io: Disk, monkeypatch: pytest.MonkeyPatch) -> None:
    path, create = io.path, Mock(wraps=tempfile.mkstemp)
    monkeypatch.setattr(tempfile, "mkstemp", create)
    monkeypatch.setattr(Path, "unlink", Mock(side_effect=REFUSED))
    same, spaced, theirs = (whole(CHOSEN), whole(CHOSEN) + b"\n", whole({"other.a": 1}))
    rows = (
        (0.00012, 0.009, 0.995, same, None),
        *((r, 0.009, t, spaced, None) for r, t in ((0.0, 0.0), (0.002, 0.998))),
        *((0.0, w, t, same, None) for w, t in ((0.3, 1.1), (0.98, 1.03), (1.2, 1.25))),
        *((0.0, 1.2, 0.0, data, p) for data, p in ((same, path), (theirs, None))),
    )
    for n, (read, write, until, data, refused) in enumerate(rows):
        create.side_effect = [DEFAULT, FULL]
        io.now, io.slow, io.until, io.denied = 0.0, read, until, refused
        io.fsync.side_effect = partial(io.write, data, False, write)
        choose("mix.volume", v := n / 10)
        assert disk.read(path) == json.loads(whole(CHOSEN | {"mix.volume": v}, later=7))
    assert io.fsync.call_count == len(rows)
