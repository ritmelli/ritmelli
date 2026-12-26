"""The log written by the real micfx.dll, with no microphone and nothing in the registry.
In src/ritmelli/machine of a clone on Windows, after `filter\\apo\\compila.bat 0.900.0`:
`uv run pytest src/ritmelli/machine/micfx_log_proof_test.py`."""
import ctypes
import json
import random
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

import ritmelli.machine.aftermath.filter_log
from ritmelli.diagnostics.journal import journal
from ritmelli.machine import installed
from ritmelli.machine.aftermath import start
from ritmelli.machine.aftermath.readers import Opening, follow, readers

BUILT = Path(__file__).parents[3] / "filter/apo/saida/micfx.dll"
MISSING, REFUSED, LIMIT = "filter.vendor_effect_missing", "filter.not_created", 1 << 20
WRITER = """
import ctypes, sys
dll, number = ctypes.WinDLL(sys.argv[1]), int(sys.argv[2])
clsid, made = (ctypes.c_uint32 * 4)(), ctypes.c_void_p()
for _ in sys.stdin:
    for number in range(number, number + 100):
        clsid[0] = number
        dll.DllGetClassObject(clsid, clsid, ctypes.byref(made))
    number += 1
    print(flush=True)
"""


def guid(text):
    return ctypes.create_string_buffer(uuid.UUID(text).bytes_le, 16)


class Filter:
    """Each call asks a host for an instance. With no vendor effect in the registry the
    DLL writes three lines: it came in, the effect is missing, and the error 0x80040154."""

    def __init__(self, app):
        self.log = app / "microfone/log/micfx.log"
        self.copy = self.log.with_name("micfx.log.1")
        self.log.parent.mkdir(parents=True)
        self.file = shutil.copy(BUILT, app / "microfone/micfx.dll")
        self.calls = self.renames = self.last = 0

    def loads(self):
        dll, factory, pointer = ctypes.WinDLL(str(self.file)), ctypes.c_void_p(), ctypes.c_void_p
        asked = guid("{00000001-0000-0000-C000-000000000046}")
        assert dll.DllGetClassObject(guid(installed.HOST_CLSIDS[0]), asked, ctypes.byref(factory)) == 0
        table = ctypes.cast(factory, ctypes.POINTER(ctypes.POINTER(pointer)))[0]
        create = ctypes.WINFUNCTYPE(ctypes.c_long, pointer, pointer, pointer, pointer)(table[3])
        unknown, made = guid("{00000000-0000-0000-C000-000000000046}"), pointer()
        self.create = lambda: create(factory, None, unknown, ctypes.byref(made)) & 0xFFFFFFFF

    def makes(self, times):
        for _ in range(times):
            assert self.create() == 0x80040154
        self.calls += times
        now = self.copy.stat().st_ino if self.copy.exists() else 0
        self.renames, self.last = self.renames + (now != self.last), now


def say(capsys, *what):
    with capsys.disabled():
        print("\nPROOF", *what, flush=True)


@pytest.mark.timeout(120)
def test_each_read_tells_the_calls_since_the_last_one(tmp_path, recorded, capsys):
    micfx, reads, held = Filter(tmp_path), 0, 0
    opening = Opening(tmp_path, threading.Event())

    def read(bookmark):
        recorded.clear()
        kept = readers["filter_log"](opening, bookmark)
        return kept, {each["code"]: each["numbers"]["count"] for each in recorded}

    bookmark, told = read(None)
    assert told == {}
    micfx.loads()
    bookmark, told = read(bookmark)
    assert told == {"filter.loaded": 1}
    random.seed(2543)
    while micfx.renames < 4:
        times, reads = random.randrange(1, 900), reads + 1
        micfx.makes(times)
        bookmark, told = read(bookmark)
        assert told == {MISSING: times, REFUSED: times}
    assert read(bookmark) == (bookmark, {})
    say(capsys, f"{reads} reads over {micfx.calls} calls and {micfx.renames} renames by the DLL: each told the calls since the last one, in both codes; one more read told nothing")
    before, renames = micfx.calls, micfx.renames
    with micfx.log.open("rb"):
        while micfx.log.stat().st_size < LIMIT * 3 // 2:
            micfx.makes(100)
        held = micfx.log.stat().st_size
        assert micfx.renames == renames
    micfx.makes(1)
    bookmark, told = read(bookmark)
    assert micfx.renames == renames + 1 and told == dict.fromkeys((MISSING, REFUSED), micfx.calls - before)
    say(capsys, f"held open here, the log grew to {held} bytes with no rename, and all its {micfx.calls - before} calls were told once")
    before, renames = micfx.calls, micfx.renames
    while micfx.renames < renames + 3:
        micfx.makes(50)
    there = b"".join(each.read_bytes() for each in (micfx.copy, micfx.log)).count(b"sem o fabricante")
    bookmark, told = read(bookmark)
    assert told[MISSING] == there and read(bookmark) == (bookmark, {})
    say(capsys, f"renamed 3 times between two reads: of {micfx.calls - before} calls, the {there} still on the disk were told")


@pytest.mark.timeout(120)
def test_the_app_reads_opens_and_closes_while_the_dll_writes(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sys, "executable", str(tmp_path / "ritmelli.exe"))
    monkeypatch.setattr(start, "FIRST_S", 0.0)
    monkeypatch.setattr(start, "EVERY_S", 0.05)
    logs, micfx, closed = tmp_path / "data/logs", Filter(tmp_path), 0

    def writes():
        while micfx.renames < 5:
            micfx.makes(20)

    with journal(logs, {"version": "0", "commit": "0", "channel": "test"}), ThreadPoolExecutor(1) as pool:
        stop = start.start(tmp_path / "data")
        while "filter_log" not in (logs.joinpath("aftermath.json").read_text() if logs.joinpath("aftermath.json").exists() else ""):
            time.sleep(0.05)
        micfx.loads()
        writing = pool.submit(writes)
        while not writing.done():
            time.sleep(random.uniform(0.2, 1.5))
            stop()
            stop, closed = start.start(tmp_path / "data"), closed + 1
        writing.result()
        time.sleep(3)
        stop()
    records = [json.loads(line) for line in logs.joinpath("diagnostics.jsonl").read_bytes().splitlines()]
    told = Counter()
    for each in records:
        told.update({each["code"]: each["numbers"]["count"]} if each["kind"] == "reason" else {})
    faults = Counter(each["fault"]["type"] for each in records if each["kind"] == "fault")
    say(capsys, f"{micfx.calls} calls, {micfx.renames} renames, the reading closed and opened {closed} times: {dict(told)}, faults {dict(faults)}")
    assert told == {"filter.loaded": 1, MISSING: micfx.calls, REFUSED: micfx.calls}


@pytest.mark.timeout(120)
def test_two_processes_with_the_filter_write_the_same_log(tmp_path, capsys):
    """Each round fills the log up to a few lines before the rename, and both processes
    write 100 lines at once, each with a number of its own, while `follow` never stops."""
    micfx, never, found, turn = Filter(tmp_path), threading.Event(), Counter(), 0
    command = [sys.executable, "-c", WRITER, str(micfx.file)]
    pipes = {"stdin": subprocess.PIPE, "stdout": subprocess.PIPE, "text": True}
    both = [subprocess.Popen([*command, str(who << 28)], **pipes) for who in (1, 2)]
    until = time.monotonic() + 45
    try:
        with ThreadPoolExecutor(2) as pool:
            while time.monotonic() < until:
                time.sleep(0.002)
                micfx.copy.unlink(missing_ok=True)
                micfx.log.write_bytes((b"x" * 62 + b"\r\n") * (LIMIT // 64 - random.randrange(50, 170)))
                bookmark, told = [micfx.log.stat().st_ino, micfx.log.stat().st_size], []
                for each in both:
                    each.stdin.write("\n")
                    each.stdin.flush()
                ends = [pool.submit(each.stdout.readline) for each in both]
                going = True
                while going:
                    going, new = not all(each.done() for each in ends), []
                    try:
                        bookmark = follow(micfx.log, micfx.copy, bookmark, never, new.append)
                    except PermissionError:
                        found["refused reads"] += 1
                        going = True
                    else:
                        told += new
                        found["reads"] += 1
                numbers = [int(each, 16) for each in re.findall(rb"clsid (\w{8}) nao e o nosso\r\n", b"".join(told))]
                made = {(who << 28) + turn * 100 + each for who in (1, 2) for each in range(100)}
                found["lines"] += len(made)
                found["lines lost"] += len(made - {*numbers})
                found["lines repeated"] += len(numbers) - len({*numbers})
                found["renames"] += micfx.copy.exists()
                turn += 1
    finally:
        for each in both:
            each.kill()
            each.wait()
    say(capsys, f"two processes: {dict(found)}")
    assert found["renames"] and not found["lines repeated"]
