"""Item 7. The real sound with no device, and a driver that holds its thread."""
import sys
import threading
import time

from ritmelli.audio import run as audio
from ritmelli.audio.device import Nothing
from ritmelli.audio.quick_sound_cache_test import idle
from ritmelli.diagnostics.calls import record_with
from ritmelli.machine.watch import start as stall_watch

told, free = [], threading.Event()
record_with(lambda record: told.append((time.perf_counter(), record)))


class Driver(Nothing):
    def voice(self) -> None:
        free.wait()


def case(name: str, before_s: float, held_s: float, after_s: float | None) -> bool:
    """The driver holds the sound from `before_s` before the watch starts, or after it when
    less than 0, and for `held_s`. The app closes `after_s` later, or with the sound held."""
    told.clear()
    free.set()
    sound = idle()
    audio.meter = sound.meter
    sound.use(Driver(), 0)
    sound.start()
    time.sleep(0.5)
    if before_s > 0:
        free.clear()
        time.sleep(before_s)
    began = time.perf_counter()
    stop = stall_watch.start()
    if before_s < 0:
        time.sleep(-before_s)
        free.clear()
    time.sleep(held_s)
    if after_s is not None:
        free.set()
        time.sleep(after_s)
    closed = time.perf_counter()
    stop()
    took = time.perf_counter() - closed
    left = any(each.name == stall_watch.NAME for each in threading.enumerate())
    free.set()
    sound.stop()
    at, stall = told[0]
    stuck = [each.get("name") for each in stall["threads"] if each.get("stuck")]
    lines = [(each["kind"], each["opens"], each["numbers"]) for _, each in told]
    unseen = at - began - stall["numbers"]["seconds"]
    print(f"{name}: {lines}, stuck {stuck}; told {at - began:.2f} s after the watch started; stopped in {took * 1000:.1f} ms")
    kinds = ["stall"] if after_s is None else ["stall", "health"]
    from_the_start = before_s < 0 or unseen < 0.5
    return [each[0] for each in lines] == kinds and stuck == ["ritmelli-sound"] and from_the_start and took < 1 and not left


passed = [
    case("still before the watch started", 0.2, 5.5, 1.5),
    case("over 0.1 s before the close", -1.5, 4.2, 0.1),
    case("still held at the close", -1.5, 4.2, None),
]
print("PASS" if all(passed) else f"FAIL {passed}")
sys.exit(not all(passed))
