"""Item 6 of the card: the time per block of each effect, 9 alternated runs of each DLL.

block_time.py <before voz.dll> <after voz.dll>
    each run is a new process; the time per block of a run is the time inside
    voz_processa over its blocks; exits with 1 when, for an effect, the median of the
    runs of after is above that of before by more than the slowest minus the fastest
    run of before
block_time.py one <voz.dll>
"""

import ctypes
import json
import subprocess
import sys
import time
from statistics import median

import numpy as np

from ritmelli.audio.messages import BLOCK, RATE
from ritmelli.features.voice.ops.effects import effects
from ritmelli.features.voice.ops.preset_of import preset_of
from ritmelli.ports.voice_dll.run import Chain, VoiceDll

RUNS = 9
BLOCKS = 1000
PASSES = 5


def voice() -> np.ndarray:
    seconds = np.arange(BLOCKS * BLOCK) / RATE
    tone = sum(np.sin(2 * np.pi * 140 * n * seconds) / n for n in range(1, 12))
    syllables = 0.5 + 0.5 * np.sin(2 * np.pi * 3 * seconds)
    hiss = np.random.default_rng(7).normal(0, 0.01, len(seconds))
    return (0.2 * tone * syllables + hiss).astype(np.float32).reshape(BLOCKS, BLOCK)


def one(path: str) -> None:
    raw = ctypes.WinDLL(path)
    raw.voz_cria.restype = ctypes.c_void_p
    dll, blocks, took = VoiceDll(raw), voice(), dict[str, tuple[float, float]]()
    for each in effects():
        preset = preset_of(each.id, RATE)
        assert preset, each.id
        chain = dll.chain(preset, RATE)
        assert isinstance(chain, Chain), each.id
        block = np.empty(BLOCK, np.float32)
        for source in blocks[:200]:
            block[:] = source
            chain.process(block)
        times = list[int]()
        for _ in range(PASSES):
            for source in blocks:
                block[:] = source
                start = time.perf_counter_ns()
                done = chain.process(block)
                times.append(time.perf_counter_ns() - start)
                assert done, each.id
        chain.close()
        took[each.id] = (sum(times) / len(times) / 1000, median(times) / 1000)
    print(json.dumps(took))


def run(path: str) -> dict[str, tuple[float, float]]:
    done = subprocess.run(
        [sys.executable, __file__, "one", path],
        capture_output=True,
        text=True,
        check=True,
        creationflags=subprocess.HIGH_PRIORITY_CLASS,
    )
    return json.loads(done.stdout)


def compare(before: str, after: str) -> bool:
    runs: dict[str, list[dict[str, tuple[float, float]]]] = {before: [], after: []}
    for _ in range(RUNS):
        for path in (before, after):
            runs[path].append(run(path))
    good = True
    print("us per block | median before | median after | rise | spread of before | typical block")
    for each in effects():
        old, new = ([r[each.id][0] for r in runs[path]] for path in (before, after))
        typical = [median(r[each.id][1] for r in runs[path]) for path in (before, after)]
        rise, spread = median(new) - median(old), max(old) - min(old)
        fine = rise <= spread
        good = good and fine
        print(
            f"ITEM time {each.id}: {median(old):.2f} | {median(new):.2f} | {rise:+.2f} | "
            f"{spread:.2f} | {typical[0]:.2f} -> {typical[1]:.2f} | {'PASS' if fine else 'FAIL'}"
        )
        print(f"  before {[round(t, 2) for t in old]}")
        print(f"  after  {[round(t, 2) for t in new]}")
    return good


if sys.argv[1] == "one":
    one(sys.argv[2])
else:
    sys.exit(0 if compare(sys.argv[1], sys.argv[2]) else 1)
