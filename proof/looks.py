"""The first part of laps.py, which also says how many times the watch looked."""
import contextlib
import io
import statistics
import sys
import time

from ritmelli.audio import run as audio
from ritmelli.audio.core import mixer_measure
from ritmelli.audio.feeder_test import opener
from ritmelli.audio.lap_test import no_dll
from ritmelli.audio.sound import Sound
from ritmelli.audio.sound_test import Heard, Realtime, drawer
from ritmelli.machine.watch import start as stall_watch

SECONDS = float(sys.argv[1]) if len(sys.argv) > 1 else 60.0
HEADROOM_MS = 30.0
measure = mixer_measure.test_a_load_and_a_gain_at_block_1500_change_the_tone_and_the_level_there
real_meter, asked = audio.meter, 0


def counted():
    global asked
    asked += 1
    return real_meter()


audio.meter = counted


@contextlib.contextmanager
def playing(watched: bool):
    """The real sound with no device, on the realtime thread of the app on Windows."""
    global asked
    if sys.platform == "win32":
        from ritmelli.ports.realtime.run import sound_thread as realtime
    else:
        realtime = Realtime()
    sound = Sound(lambda: None, no_dll, opener(), drawer(), 12000, realtime, Heard(), None, None)
    audio.attach(sound, lambda _: None, lambda _file, _done: lambda: None)
    asked = 0
    stop = stall_watch.start() if watched else lambda: None
    sound.start()
    yield sound
    stop()
    sound.stop()


def measured(watched: bool) -> set[str]:
    said = set()
    began = time.perf_counter()
    with playing(watched):
        for _ in range(40):
            with contextlib.redirect_stdout(out := io.StringIO()):
                measure()
            said.add(out.getvalue())
        print(f'watched {watched}: {time.perf_counter() - began:.1f} s, {asked} looks')
    return said


def laps(watched: bool) -> tuple[int, float]:
    with playing(watched) as sound:
        time.sleep(SECONDS)
        count, longest = int(sound.laps.counts.sum()), sound.laps.max_ms
    print(f"watch {'on ' if watched else 'off'}: {count} laps, the longest {longest:.2f} ms, {asked} looks", flush=True)
    return count, longest


print(len(measured(False) | measured(True)), 'output(s)')
