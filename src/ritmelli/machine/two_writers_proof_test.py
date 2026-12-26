"""A throwaway measure: two processes, each with its own micfx.dll loaded from the same
folder, write the same log while the reader of the app goes over it. Each call writes one
line with a number of its own, so each lost line is known by name."""

import collections
import ctypes
import mmap
import random
import re
import shutil
import statistics
import subprocess
import sys
import threading
import time
import traceback
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

from ritmelli.machine.aftermath.readers import follow

ROOT = Path(__file__).parents[3]
BUILT = ROOT / "filter" / "apo" / "saida" / "micfx.dll"
LIMIT = 1 << 20
ID = re.compile(rb"clsid ([12][0-9a-f]{7}) nao e o nosso\r\n")
WRITER = r"""
import ctypes, mmap, random, sys, time
dll = ctypes.WinDLL(sys.argv[1])
who = int(sys.argv[2])
file = open(sys.argv[3], "r+b")
ints = (ctypes.c_uint32 * 16).from_buffer(mmap.mmap(file.fileno(), 64))
clsid, iid, made = (ctypes.c_uint32 * 4)(), (ctypes.c_uint32 * 4)(), ctypes.c_void_p()
number = last = 0
ints[9 + who] = 1
while not ints[4]:
    if ints[0] == last:
        continue
    last = ints[0]
    gap = ints[6] / 1e6
    for _ in range(ints[5]):
        if ints[4]:
            break
        clsid[0] = (who + 1) << 28 | number
        dll.DllGetClassObject(clsid, iid, ctypes.byref(made))
        number += 1
        if gap:
            time.sleep(random.random() * gap)
    ints[7 + who] = number
    ints[1 + who] = last
"""


def copied(two: "Two") -> bytes:
    for _ in range(200):
        try:
            return two.copy.read_bytes()
        except FileNotFoundError:
            return b""
        except PermissionError:
            time.sleep(0.0005)
    raise TimeoutError


def ids(data: bytes) -> list[int]:
    return [int(each, 16) for each in ID.findall(data)]


class Two:
    def __init__(self, app: Path) -> None:
        folder = app / "microfone"
        self.log = folder / "log" / "micfx.log"
        self.copy = folder / "log" / "micfx.log.1"
        self.log.parent.mkdir(parents=True)
        dll = shutil.copy(BUILT, folder / "micfx.dll")
        shared = app / "shared"
        shared.write_bytes(bytes(64))
        self.file = shared.open("r+b")
        self.map = mmap.mmap(self.file.fileno(), 64)
        self.ints = (ctypes.c_uint32 * 16).from_buffer(self.map)
        command = [sys.executable, "-c", WRITER, str(dll)]
        self.children = [subprocess.Popen([*command, str(who), str(shared)]) for who in (0, 1)]
        while not (self.ints[9] and self.ints[10]):
            time.sleep(0.01)

    def go(self, times: int, gap_us: int) -> None:
        self.ints[5], self.ints[6] = times, gap_us
        self.ints[0] += 1

    def going(self) -> bool:
        return self.ints[1] != self.ints[0] or self.ints[2] != self.ints[0]

    def made(self) -> tuple[int, int]:
        return self.ints[7], self.ints[8]

    def stop(self) -> None:
        self.ints[4] = 1
        for each in self.children:
            assert each.wait(20) == 0


    def kill(self) -> None:
        for each in self.children:
            if each.poll() is None:
                each.kill()
                each.wait(10)


@contextmanager
def two_of(app: Path, capsys) -> Iterator[Two]:
    two = Two(app)
    try:
        yield two
    except BaseException:
        with capsys.disabled():
            say("BROKE", *traceback.format_exc().splitlines())
        raise
    finally:
        two.kill()


REFUSED = collections.Counter()


def read(two: Two, mark, told: list[bytes]):
    """What the app does: a read that breaks keeps the bookmark, and the next goes on."""
    before = len(told)
    try:
        return follow(two.log, two.copy, mark, threading.Event(), told.append)
    except OSError as error:
        frames = traceback.extract_tb(error.__traceback__)
        at = [each.line for each in frames if each.filename.endswith("readers.py")]
        REFUSED[f"{type(error).__name__} winerror={error.winerror} errno={error.errno} {Path(error.filename or '').name} at {at[:1]} told={len(told) - before}"] += 1
        return mark


def say(*what: object) -> None:
    print("PROOF", *what, flush=True)


@pytest.mark.timeout(200)
def test_non_stop(tmp_path: Path, capsys) -> None:
    with two_of(tmp_path, capsys) as two:
        non_stop(two, capsys)


def non_stop(two: Two, capsys) -> None:
    told, reads = [], 0
    REFUSED.clear()
    mark, switches, opens = [], [], []
    began = time.perf_counter()
    two.go(0x0FFFFFFF, 0)
    while time.perf_counter() - began < 75:
        opens.append(time.perf_counter())
        now = read(two, mark, told)
        reads += 1
        if mark and now and now[0] != mark[0]:
            time.sleep(0.003)
            data = copied(two)
            switches.append((len(told), len(data), data))
        mark = now
    took = time.perf_counter() - began
    two.stop()
    mark = read(two, mark, told)
    made = [(who + 1) << 28 | n for who in (0, 1) for n in range(two.made()[who])]
    place, count = {}, collections.Counter()
    for index, block in enumerate(told):
        for each in ids(block):
            place[each] = index
            count[each] += 1
    lost = [each for each in made if each not in place]
    late = {each for _, _, data in switches for each in ids(data)}
    small = [(at, size) for at, size, _ in switches if size <= LIMIT]
    way_a = [each for each in lost if each in late]
    rest = [each for each in lost if each not in late]
    way_b, neither = collections.Counter(), []
    for each in rest:
        before, after = each - 1, each + 1
        while before not in place and before & 0xFFFFFFF:
            before -= 1
        while after not in place and after & 0xFFFFFFF < two.made()[(each >> 28) - 1]:
            after += 1
        low, high = place.get(before, 0), place.get(after, len(told))
        near = [at for at, _ in small if low - 2 <= at <= high + 2]
        if near:
            way_b[near[0]] += 1
        else:
            neither.append(hex(each))
    gaps = [b - a for a, b in zip(opens, opens[1:], strict=False)]
    with capsys.disabled():
        print()
        say(f"NON-STOP {took:.0f} s: {len(made)} lines of {two.made()}, {len(made) / took:.0f} a second; {reads} reads, {statistics.median(gaps) * 1000:.2f} ms from one to the next (median), {max(gaps) * 1000:.0f} ms at most")
        say(f"NON-STOP the reader went on to another file {len(switches)} times, {len(small)} of them with a copy of at most 1 MiB (the second process renamed the new file over it), of {sorted(size for _, size in small)[:12]} bytes")
        say(f"NON-STOP lost {len(lost)} lines: way A {len(way_a)}, way B {sum(way_b.values())} in {len(way_b)} times {sorted(way_b.values())}, neither {len(neither)} {neither[:10]}; repeated {sum(n > 1 for n in count.values())}")
        say(f"NON-STOP reads that broke, of {reads}: {dict(REFUSED)}")


def trials(two: Two, name: str, seconds: float, times: int, gap_us: int, reading: bool) -> None:
    random_ = random.Random(2543)
    REFUSED.clear()
    room = times * 2 * 72
    done = reads = lines = 0
    renames = collections.Counter()
    lost, lost_each = collections.Counter(), collections.defaultdict(list)
    repeated, took = 0, 0.0
    until = time.perf_counter() + seconds
    while time.perf_counter() < until:
        time.sleep(0.002)
        for each in (two.log, two.copy):
            each.unlink(missing_ok=True)
        fill = b"x" * 62 + b"\r\n"
        size = LIMIT - random_.randrange(room // 4, room * 3 // 4)
        two.log.write_bytes(fill * (size // 64))
        mark, told = [two.log.stat().st_ino, two.log.stat().st_size], []
        first = two.made()
        began = time.perf_counter()
        two.go(times, gap_us)
        while two.going():
            if reading:
                mark = read(two, mark, told)
                reads += 1
            else:
                time.sleep(0.001)
        took += time.perf_counter() - began
        if reading:
            mark = read(two, mark, told)
        copy = two.copy.read_bytes() if two.copy.exists() else b""
        there = ids(copy)
        seen = ids(b"".join(told)) if reading else there + ids(two.log.read_bytes())
        made = {(w + 1) << 28 | n for w in (0, 1) for n in range(first[w], two.made()[w])}
        assert len(made) == times * 2
        kind = "none" if not copy else "twice" if len(copy) <= LIMIT else "once"
        renames[kind] += 1
        missing = made - set(seen)
        repeated += len(seen) - len(set(seen))
        if missing:
            way = "B" if kind == "twice" else "A" if missing <= set(there) else "neither"
            lost[way] += 1
            lost_each[way].append(len(missing))
        done += 1
        lines += len(made)
    each = {way: (min(n), statistics.median(n), max(n)) for way, n in lost_each.items()}
    say(f"{name}: {done} times the log passed 1 MiB with both writing, {lines / took:.0f} lines a second; the log was renamed {dict(renames)}; times that lost a line, by way: {dict(lost)}; lines lost each time (least, median, most): {each}; repeated {repeated}" + (f"; {reads} reads, one each {took / reads * 1000:.2f} ms; reads that broke: {dict(REFUSED)}" if reading else ""))


@pytest.mark.timeout(300)
def test_around_the_rename(tmp_path: Path, capsys) -> None:
    with two_of(tmp_path, capsys) as two, capsys.disabled():
        print()
        trials(two, "NO READER, non-stop", 40, 100, 0, reading=False)
        trials(two, "READER NON-STOP, non-stop", 60, 100, 0, reading=True)
        trials(two, "NO READER, a line each 2.5 ms on average in each process", 35, 30, 5000, reading=False)
        two.stop()


A = ROOT / "src/ritmelli/machine/aftermath"
SWAPS = [
    ("readers.py", "suppress(FileNotFoundError)", "suppress(OSError)"),
    ("readers.py", "suppress(FileNotFoundError)", "suppress(FileNotFoundError, PermissionError)"),
    ("filter_log.py", "diagnostics.reason(code, **", "diagnostics.health(code, opens=True, **"),
    ("filter_log.py", r'rb"efeito SEM MEMORIA \("', 'rb"anel SEM, vaga"'),
    ("filter_log.py", "= int(said[1], 0)", '= max(numbers.get("winerror", 0), int(said[1], 0))'),
    ("filter_log.py", "if said.lastindex:", "if said.lastindex and int(said[1], 0):"),
]


@pytest.mark.timeout(120)
def test_one_change_at_a_time(capsys) -> None:
    command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(A / "filter_log_test.py")]
    with capsys.disabled():
        print()
        for name, old, new in [("readers.py", "suppress", "suppress"), *SWAPS]:
            file = A / name
            clean = file.read_bytes()
            text = clean.decode()
            assert old == new or text.count(old) == 1, old
            try:
                file.write_bytes(text.replace(old, new).encode())
                done = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)
            finally:
                file.write_bytes(clean)
            failed = [line.split("::")[-1][:60] for line in done.stdout.splitlines() if line.startswith("FAILED")]
            say(f"CHANGE on Windows {old!r} -> {new!r}: {'fails' if done.returncode else 'passes'} {failed}")
            assert bool(done.returncode) == (old != new)
