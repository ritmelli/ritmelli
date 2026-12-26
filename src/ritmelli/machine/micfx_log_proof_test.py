"""A throwaway proof: the log is written by the real micfx.dll, loaded in this process
from a temporary folder, with no microphone and nothing of the filter in the registry."""

import ctypes
import json
import random
import shutil
import sys
import threading
import time
import uuid
from pathlib import Path

import pytest

import ritmelli.machine.aftermath.filter_log  # noqa: F401
from ritmelli.diagnostics.journal import journal
from ritmelli.machine import installed
from ritmelli.machine.aftermath import start
from ritmelli.machine.aftermath.readers import Opening, readers

BUILT = Path(__file__).parents[3] / "filter" / "apo" / "saida" / "micfx.dll"
CLASS_NOT_REGISTERED = 0x80040154
MISSING, REFUSED, LOADED = b"sem o fabricante", b"CreateInstance: hr=", b"carregada"


def guid(text: str) -> ctypes.Array:
    return ctypes.create_string_buffer(uuid.UUID(text).bytes_le, 16)


FACTORY = guid("{00000001-0000-0000-C000-000000000046}")
UNKNOWN = guid("{00000000-0000-0000-C000-000000000046}")


class Filter:
    def __init__(self, app: Path) -> None:
        folder = app / "microfone"
        self.log = folder / "log" / "micfx.log"
        self.copy = folder / "log" / "micfx.log.1"
        self.log.parent.mkdir(parents=True)
        self.dll = ctypes.WinDLL(str(shutil.copy(BUILT, folder / "micfx.dll")))
        self.calls = 0

    def asked_for_its_classes(self) -> None:
        self.creates = []
        for clsid in installed.HOST_CLSIDS:
            factory = ctypes.c_void_p()
            got = self.dll.DllGetClassObject(guid(clsid), FACTORY, ctypes.byref(factory))
            assert got == 0, hex(got & 0xFFFFFFFF)
            vtable = ctypes.cast(factory, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))
            pointer = ctypes.c_void_p
            create = ctypes.WINFUNCTYPE(ctypes.c_long, pointer, pointer, pointer, pointer)
            self.creates.append((create(vtable[0][3]), factory))

    def makes(self, times: int) -> None:
        made = ctypes.c_void_p()
        for _ in range(times):
            create, factory = self.creates[self.calls % len(self.creates)]
            answer = create(factory, None, UNKNOWN, ctypes.byref(made))
            assert answer & 0xFFFFFFFF == CLASS_NOT_REGISTERED, hex(answer & 0xFFFFFFFF)
            self.calls += 1

    def on_disk(self, text: bytes) -> int:
        files = [each for each in (self.copy, self.log) if each.exists()]
        return sum(each.read_bytes().count(text) for each in files)

    def copied(self) -> int:
        return self.copy.stat().st_ino if self.copy.exists() else 0


def file_system(path: Path) -> str:
    name = ctypes.create_unicode_buffer(64)
    ctypes.windll.kernel32.GetVolumeInformationW(
        f"{path.drive}\\", None, 0, None, None, None, name, 64
    )
    return name.value


@pytest.mark.timeout(200)
def test_read_by_read(tmp_path: Path, recorded, capsys) -> None:
    read = readers["filter_log"]
    say = lambda *what: print("PROOF", *what, flush=True)
    with capsys.disabled():
        print()
        say("file system of the log:", file_system(tmp_path))
        micfx = Filter(tmp_path)
        opening, never = Opening(tmp_path, threading.Event()), []
        mark = read(opening, None)
        say("loaded; before any class is asked:", mark, "log exists:", micfx.log.exists())
        micfx.asked_for_its_classes()
        mark = read(opening, mark)
        say("asked for its classes:", [(r["code"], r["numbers"]) for r in recorded])
        assert [(r["code"], r["numbers"]) for r in recorded] == [("filter.loaded", {"count": 1})]
        renames = reads = across = 0
        random.seed(2543)
        while renames < 4:
            recorded.clear()
            times, before = random.randrange(1, 900), micfx.copied()
            micfx.makes(times)
            renamed = micfx.copied() != before
            mark = read(opening, mark)
            got = {r["code"]: r["numbers"] for r in recorded}
            each = {"count": times, "winerror": CLASS_NOT_REGISTERED}
            assert got == {"filter.vendor_effect_missing": {"count": times}, "filter.not_created": each}
            reads, renames, across = reads + 1, renames + renamed, across + renamed
        say(f"{reads} reads, {micfx.calls} calls, the DLL renamed its log {renames} times: each read told the calls since the last one, exactly")
        recorded.clear()
        assert read(opening, mark) == mark and recorded == []
        say("one more read with no call: nothing")

        with micfx.log.open("rb"):
            held, since = micfx.copied(), micfx.calls
            while micfx.log.stat().st_size < (3 << 19):
                micfx.makes(100)
            assert micfx.copied() == held
            size = micfx.log.stat().st_size
        micfx.makes(1)
        assert micfx.copied() != held and micfx.log.stat().st_size < 1000
        mark = read(opening, mark)
        counts = {r["code"]: r["numbers"]["count"] for r in recorded}
        assert set(counts.values()) == {micfx.calls - since}, counts
        say(f"the log held open here grew to {size} bytes with no rename, and was renamed once it was let go: {micfx.calls - since} calls, {counts}")

        recorded.clear()
        since, gone, last = micfx.calls, 0, micfx.copied()
        while gone < 3:
            micfx.makes(50)
            gone, last = gone + (micfx.copied() != last), micfx.copied()
        there = {text: micfx.on_disk(text) for text in (MISSING, REFUSED)}
        mark = read(opening, mark)
        counts = {r["code"]: r["numbers"]["count"] for r in recorded}
        say(f"renamed 3 times between two reads: {micfx.calls - since} calls, {there} still on the disk, {counts}")
        assert counts == {"filter.vendor_effect_missing": there[MISSING], "filter.not_created": there[REFUSED]}
        recorded.clear()
        assert read(opening, mark) == mark and recorded == never


@pytest.mark.timeout(200)
def test_with_the_app_reading_while_the_dll_writes(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(sys, "executable", str(tmp_path / "ritmelli.exe"))
    monkeypatch.setattr(start, "FIRST_S", 0.0)
    monkeypatch.setattr(start, "EVERY_S", 0.05)
    data = tmp_path / "data"
    marks, file = data / "logs" / "aftermath.json", data / "logs" / "diagnostics.jsonl"
    micfx, renames, failed = Filter(tmp_path), 0, []

    def told() -> tuple[dict[str, int], int, list]:
        records = [json.loads(line) for line in file.read_bytes().splitlines()]
        sums: dict[str, int] = {}
        for each in records:
            if each["kind"] == "reason":
                sums[each["code"]] = sums.get(each["code"], 0) + each["numbers"]["count"]
        lines = sum(each["kind"] == "reason" for each in records)
        return sums, lines, [each for each in records if each["kind"] == "fault"]

    def writes() -> None:
        nonlocal renames
        try:
            last = 0
            while renames < 5:
                micfx.makes(20)
                now = micfx.copied()
                renames, last = renames + (now != last), now
        except BaseException as error:
            failed.append(error)

    with capsys.disabled():
        print()
        with journal(data / "logs", {"version": "0", "commit": "0", "channel": "test"}):
            stop = start.start(data)
            while not (marks.exists() and "filter_log" in marks.read_text()):
                time.sleep(0.05)
            micfx.asked_for_its_classes()
            writer = threading.Thread(target=writes)
            began = time.monotonic()
            writer.start()
            closed = 0
            while writer.is_alive():
                time.sleep(random.uniform(0.2, 1.5))
                stop()
                stop = start.start(data)
                closed += 1
            took = time.monotonic() - began
            time.sleep(6)
            stop()
        assert failed == []
        sums, lines, faults = told()
        print(f"PROOF at the same time, in {took:.1f} s: {micfx.calls} calls, {renames} renames by the DLL, the reading closed and opened {closed} times, {lines} records in the journal: {sums}; faults: {faults}", flush=True)
        assert faults == []
        assert sums == {"filter.loaded": 1, "filter.vendor_effect_missing": micfx.calls, "filter.not_created": micfx.calls}
