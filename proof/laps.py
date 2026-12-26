"""Item 6. The short measure of the sound and the laps of the real Sound, each with the
watch off and on in the same process. Usage: laps.py [<seconds of a run>]"""

import contextlib
import io
import statistics
import sys
import threading
import time

from ritmelli.audio import run as audio
from ritmelli.audio.core import mixer_measure
from ritmelli.audio.feeder_test import opener
from ritmelli.audio.lap_test import no_dll
from ritmelli.audio.sound import Sound
from ritmelli.audio.sound_test import Heard, Realtime, drawer
from ritmelli.diagnostics.calls import record_with
from ritmelli.machine.watch import start as stall_watch

SECONDS = float(sys.argv[1]) if len(sys.argv) > 1 else 60.0
HEADROOM_MS = 30.0
SETS = 6
asked = 0
real_meter = audio.meter
told: list[object] = []


def counted():
    global asked
    asked += 1
    return real_meter()


@contextlib.contextmanager
def watching(on: bool):
    global asked
    asked = 0
    audio.meter = counted
    stop = stall_watch.start() if on else (lambda: None)
    try:
        yield
        alive = any(each.name == stall_watch.NAME for each in threading.enumerate())
        assert alive is on
    finally:
        stop()
        audio.meter = real_meter


def realtime():
    if sys.platform == "win32":
        from ritmelli.ports.realtime.run import sound_thread

        return sound_thread
    return Realtime()


def sounding() -> Sound:
    sound = Sound(
        lambda: None, no_dll, opener(), drawer(), 12000, realtime(), Heard(), None, None
    )
    audio.attach(sound, lambda _: None, lambda _file, _done: lambda: None)
    return sound


def measured(on: bool, times: int) -> list[str]:
    """The numbers the measure prints, once for each time it runs."""
    sound = sounding()
    sound.start()
    said = []
    with watching(on):
        time.sleep(2.5 if on else 0)
        for _ in range(times):
            with contextlib.redirect_stdout(out := io.StringIO()):
                mixer_measure.test_a_load_and_a_gain_at_block_1500_change_the_tone_and_the_level_there()
            said.append(out.getvalue())
        turns = asked
    sound.stop()
    print(f"the measure, {times} times, watch {'on' if on else 'off'}: {turns} turns of the watch, {len(set(said))} different outputs")
    return said


def laps(on: bool) -> tuple[int, float]:
    sound = sounding()
    with watching(on):
        sound.start()
        time.sleep(SECONDS)
        count, longest = int(sound.laps.counts.sum()), sound.laps.max_ms
        turns = asked
    sound.stop()
    print(f"  watch {'on ' if on else 'off'}: {count} laps, the longest {longest:.2f} ms, {turns} turns of the watch", flush=True)
    return count, longest


def main() -> int:
    record_with(told.append)
    wrong = []
    without, with_it = measured(False, 40), measured(True, 40)
    print(with_it[0], end="")
    if len({*without, *with_it}) != 1:
        wrong.append("the measure prints other numbers with the watch on")
    for number in range(1, SETS + 1):
        print(f"set {number}, {SECONDS:g} s each, by turns", flush=True)
        ran = [(on, *laps(on)) for on in (False, True) * 3]
        off, on = ([each[1:] for each in ran if each[0] is way] for way in (False, True))
        medians = [statistics.median(count for count, _ in each) for each in (off, on)]
        longest = [max(ms for _, ms in each) for each in (off, on)]
        part = medians[1] / medians[0]
        print(f"  medians {medians[0]} off, {medians[1]} on: {part:.1%}; longest {longest[0]:.2f} ms off, {longest[1]:.2f} ms on", flush=True)
        if longest[0] >= HEADROOM_MS:
            print("  a lap with the watch off reached 30 ms: this set measures the machine, and runs again")
            continue
        if part < 0.95 or longest[1] >= HEADROOM_MS:
            wrong.append(f"set {number} is past the bar")
        break
    else:
        wrong.append("each set measured the machine")
    print(f"records told: {len(told)}")
    if told:
        wrong.append(f"told: {told}")
    print("ITEM 6: " + ("; ".join(wrong) if wrong else "OK"))
    return bool(wrong)


if __name__ == "__main__":
    sys.exit(main())
