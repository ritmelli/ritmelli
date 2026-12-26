"""Item 6, what makes a long lap. The same sound as laps.py, by turns with the watch off and
on. It writes down each lap of 10 ms or more and each turn of the watch, on one clock, and
says which of the two meet. Usage: longest.py [<seconds of a run>] [<runs of each>]"""
import sys
import time

from ritmelli.audio import run as audio
from ritmelli.audio.feeder_test import opener
from ritmelli.audio.lap_test import no_dll
from ritmelli.audio.sound import Sound
from ritmelli.audio.sound_test import Heard, Realtime, drawer
from ritmelli.machine.watch import start as stall_watch

SECONDS = float(sys.argv[1]) if len(sys.argv) > 1 else 60.0
RUNS = int(sys.argv[2]) if len(sys.argv) > 2 else 15
HEADROOM_MS = 30.0
turns: list[tuple[float, float]] = []
real_turn = stall_watch.StallWatch.turn


def timed(watch, now, /, *, last):
    began = time.perf_counter()
    real_turn(watch, now, last=last)
    turns.append((began, time.perf_counter()))


stall_watch.StallWatch.turn = timed


def ran(watched: bool) -> tuple[list[tuple[float, float]], int]:
    if sys.platform == "win32":
        from ritmelli.ports.realtime.run import sound_thread as realtime
    else:
        realtime = Realtime()
    sound = Sound(lambda: None, no_dll, opener(), drawer(), 12000, realtime, Heard(), None, None)
    audio.attach(sound, lambda _: None, lambda _file, _done: lambda: None)
    long, add = [], sound.laps.add

    def added(seconds: float) -> None:
        add(seconds)
        if seconds >= 0.010:
            long.append((time.perf_counter() - seconds, time.perf_counter()))

    sound.laps.add = added
    turns.clear()
    stop = stall_watch.start() if watched else lambda: None
    sound.start()
    time.sleep(SECONDS)
    count = int(sound.laps.counts.sum())
    stop()
    sound.stop()
    return long, count


met, past, slowest = [], {False: 0, True: 0}, 0.0
for number in range(1, RUNS + 1):
    for watched in (False, True):
        long, count = ran(watched)
        slowest = max([slowest, *((end - began) * 1000 for began, end in turns)])
        said = []
        for began, end in long:
            ms = (end - began) * 1000
            meets = any(b < end and began < e for b, e in turns)
            near = min((abs(b - began) for b, _ in turns), default=None)
            past[watched] += ms >= HEADROOM_MS
            if meets:
                met.append(ms)
            told = "" if near is None else f", {'MEETS a turn' if meets else f'{near * 1000:.0f} ms from the nearest turn'}"
            said.append(f"{ms:.1f} ms{told}")
        print(f"{number:2} watch {'on ' if watched else 'off'}: {count} laps, {len(turns)} turns; laps of 10 ms or more: {'; '.join(said) or 'none'}", flush=True)
print(f"laps of 30 ms or more: {past[False]} off, {past[True]} on; the slowest turn of the watch {slowest:.3f} ms")
print(f"laps of 10 ms or more that meet a turn: {[round(each, 1) for each in met] or 'none'}")
bad = any(each >= HEADROOM_MS for each in met)
print("FAIL" if bad else "PASS")
sys.exit(bad)
