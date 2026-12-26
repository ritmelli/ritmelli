"""Do the long laps of the sound meet a look of the stall watch? The real sound with no device, on the
realtime thread, with the watch off and on in a shuffled order. On one clock it writes down each lap of
10 ms or more, each look, each garbage collection and each stop of a process apart (witness.py).
Usage: near.py <shard> [<runs of each>] [<seconds of a run>]"""
import contextlib
import gc
import io
import json
import os
import random
import subprocess
import sys
import tempfile
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

from ritmelli.audio import run as audio
from ritmelli.audio.core import mixer_measure
from ritmelli.audio.feeder_test import opener
from ritmelli.audio.lap_test import no_dll
from ritmelli.audio.sound import Sound
from ritmelli.audio.sound_test import Heard, Realtime, drawer
from ritmelli.machine.watch import start as stall_watch

SHARD = int(sys.argv[1])
EACH = int(sys.argv[2]) if len(sys.argv) > 2 else 16
SECONDS = float(sys.argv[3]) if len(sys.argv) > 3 else 60.0
LONG_S, HEADROOM_MS = 0.010, 30.0
measure = mixer_measure.test_a_load_and_a_gain_at_block_1500_change_the_tone_and_the_level_there
clock = time.perf_counter


class Look:
    """`due` is when the wait of the watch had to end, `woke` when it did, and `ended` when the watch
    waits again. From `due` on it may ask for the interpreter."""

    def __init__(self, due: float, woke: float) -> None:
        self.due, self.woke, self.ended = due, woke, woke


looks: list[Look] = []
collections: list[tuple[float, float, int, str]] = []
collecting = 0.0


class Timed(threading.Event):
    def wait(self, timeout: float | None = None) -> bool:
        asked = clock()
        looks[-1].ended = asked
        stopped = super().wait(timeout)
        woke = clock()
        looks.append(Look(min(asked + (timeout or 0.0), woke), woke))
        return stopped


def collected(phase: str, info: dict[str, int]) -> None:
    global collecting
    if phase == "start":
        collecting = clock()
    elif clock() - collecting >= 0.001:
        collections.append((collecting, clock(), info["generation"], threading.current_thread().name))


stall_watch.Event = Timed
gc.callbacks.append(collected)


def apart(began: float, ended: float, other_began: float, other_ended: float) -> float:
    """The milliseconds between the two, 0 when they meet."""
    return max(0.0, other_began - ended, began - other_ended) * 1000


def ran(watched: bool, seconds: float) -> dict[str, object]:
    if sys.platform == "win32":
        from ritmelli.ports.realtime.run import sound_thread as realtime
    else:
        realtime = Realtime()
    sound = Sound(lambda: None, no_dll, opener(), drawer(), 12000, realtime, Heard(), None, None)
    audio.attach(sound, lambda _: None, lambda _file, _done: lambda: None)
    long, add = list[tuple[float, float]](), sound.laps.add

    def added(lap: float) -> None:
        add(lap)
        if lap >= LONG_S:
            now = clock()
            long.append((now - lap, now))

    sound.laps.add = added
    looks.clear()
    collections.clear()
    began = clock()
    looks.append(Look(began, began))
    stop = stall_watch.start() if watched else lambda: None
    sound.start()
    time.sleep(seconds)
    closed, count = clock(), int(sound.laps.counts.sum())
    stop()
    sound.stop()
    hour = time.time() - clock()
    told = []
    for lap_began, lap_ended in long:
        if lap_ended > closed:
            continue
        lap = {
            "ms": round((lap_ended - lap_began) * 1000, 2),
            "ended_at": datetime.fromtimestamp(hour + lap_ended, UTC).strftime("%H:%M:%S.%f")[:-3],
            "second": round(lap_ended - began, 3),
        }
        if watched:
            near = min(looks, key=lambda each: apart(lap_began, lap_ended, each.woke, each.ended))
            lap["look_ms"] = round(apart(lap_began, lap_ended, near.woke, near.ended), 3)
            lap["due_ms"] = round(min(apart(lap_began, lap_ended, each.due, each.ended) for each in looks), 3)
            lap["look_from_lap_start_ms"] = round((near.woke - lap_began) * 1000, 3)
            lap["look_took_ms"] = round((near.ended - near.woke) * 1000, 3)
        lap["collections"] = [
            [round((e - b) * 1000, 2), generation, name]
            for b, e, generation, name in collections
            if not apart(lap_began, lap_ended, b, e)
        ]
        lap["raw"] = [lap_began, lap_ended]
        told.append(lap)
    done = [each for each in looks[1:] if each.woke < closed]
    return {
        "watched": watched,
        "laps": count,
        "looks": len(done),
        "slowest_look_ms": round(max(((e.ended - e.woke) * 1000 for e in done), default=0.0), 3),
        "latest_wake_ms": round(max(((e.woke - e.due) * 1000 for e in done), default=0.0), 3),
        "slowest_collection_ms": round(max(((e - b) * 1000 for b, e, *_ in collections), default=0.0), 2),
        "long": told,
    }


def said(name: str, run: dict[str, object]) -> None:
    print(name, json.dumps(run), flush=True)


print("runner", os.environ.get("RUNNER_NAME", "none"), "processors", os.cpu_count(), "python", sys.version.split()[0], flush=True)
print("clock", clock(), "is", datetime.now(UTC).isoformat(), flush=True)
for _ in range(80):
    with contextlib.redirect_stdout(io.StringIO()):
        measure()

real_turn = stall_watch.StallWatch.turn


def holding(watch: object, now: float, /, *, last: bool) -> None:
    real_turn(watch, now, last=last)
    sum(range(4_000_000))


stall_watch.StallWatch.turn = holding
said("CONTROL", ran(True, min(SECONDS, 10.0)))
stall_watch.StallWatch.turn = real_turn

order = [False, True] * EACH
random.Random(SHARD).shuffle(order)
runs = []
with tempfile.TemporaryDirectory() as folder:
    file = Path(folder) / "witness.txt"
    witness = subprocess.Popen([sys.executable, "proof/witness.py", str(file)], stdin=subprocess.PIPE)
    time.sleep(3)
    for watched in order:
        runs.append(ran(watched, SECONDS))
        said("RUN", runs[-1])
    witness.communicate()
    stops = [tuple(map(float, line.split())) for line in file.read_text("utf-8").splitlines()]
print("witness", witness.returncode, "first at", stops[0][0], "stops", [(round(b, 3), round((e - b) * 1000, 1)) for b, e in stops[1:]], flush=True)
for run in runs:
    for lap in run["long"]:
        b, e = lap["raw"]
        said("LONG", {"watched": run["watched"], **lap, "witness_stopped_ms": [round((y - x) * 1000, 1) for x, y in stops[1:] if not apart(b, e, x, y)]})
for watched in (False, True):
    side = [run for run in runs if run["watched"] == watched]
    past = [sum(lap["ms"] >= limit for run in side for lap in run["long"]) for limit in (10.0, HEADROOM_MS)]
    print(f"SHARD {SHARD} watch {'on' if watched else 'off'}: {len(side)} runs, laps of 10 ms or more {past[0]}, of 30 ms or more {past[1]}", flush=True)
