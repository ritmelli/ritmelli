"""How many streams and handles stay open after 1, 2 and 20 tries, on each path that opens a device, with the code of the
app and the real sounddevice and PortAudio. On Windows the sound card is a virtual cable, and the handles are those of
the process. On Linux it is the null output of ALSA, and they are the open files.

Usage: python handles_measure.py [folder]   folder: a copy of src/ritmelli/ports/sound_device of another commit to measure
CASES in the environment keeps only the cases whose name has one of its words, split by a comma. On Linux each reopen reads
the devices again for about a second, so give each of those cases its own machine.
A stream counts from the Pa_OpenStream that made it to its Pa_CloseStream, or to the Pa_Terminate that closes them all.
"refused" is an open that PortAudio refuses. "not started" is one that opens and whose Pa_StartStream fails. On Windows
"held" is a real hold in exclusive mode by another process."""
import gc
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from unittest import mock

WINDOWS = sys.platform == "win32"
if sys.argv[1:2] == ["hold"]:
    import sounddevice as sd

    at = next(i for i, d in enumerate(sd.query_devices()) if d["name"] == sys.argv[2] and d["max_output_channels"] and "WASAPI" in sd.query_hostapis(d["hostapi"])["name"])
    with sd.OutputStream(device=at, channels=2, samplerate=48000, dtype="int16", extra_settings=sd.WasapiSettings(exclusive=True)):
        print("HELD", flush=True)
        sys.stdin.readline()
    sys.exit()

import ritmelli.ports.sound_device as package

if len(sys.argv) > 1:
    package.__path__[:] = [str(Path(sys.argv[1]).resolve())]

import ctypes

if not WINDOWS:
    ctypes.WinDLL = ctypes.CDLL

import sounddevice as sd

from ritmelli.ports.sound_device import start, wasapi, watch
from ritmelli.ports.win_volume.run import Devices
from ritmelli.ports.win_volume.run import devices as listed_by_windows

real = sd._lib
if WINDOWS:
    MIC, OUT = "CABLE Output (VB-Audio Virtual Cable)", "Speakers (VB-Audio Virtual Cable)"
    kernel = ctypes.WinDLL("kernel32")
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    read_list = listed_by_windows

    def handles():
        count = ctypes.c_ulong()
        kernel.GetProcessHandleCount(ctypes.c_void_p(kernel.GetCurrentProcess()), ctypes.byref(count))
        return count.value
else:
    MIC = OUT = "default"
    apis = sd.query_hostapis

    def all_wasapi(index=None):
        return [{**each, "name": "WASAPI"} for each in apis()] if index is None else apis(index)

    sd.query_hostapis = all_wasapi
    sd.WasapiSettings = lambda **_: None
    wasapi.enter_com = start.rescan.__globals__["enter_com"] = lambda: None
    start.target_of_mic = lambda _name: 1234
    read_list = lambda: Devices((MIC,), (OUT,), MIC, OUT)

    def handles():
        return len(os.listdir("/proc/self/fd"))


class Counting:
    """The library of sounddevice, with a list of the streams open in it and the failures asked for."""

    def __init__(self):
        self.open, self.fails, self.slow, self.opens = {}, None, 0.0, 0

    def __getattr__(self, name):
        return getattr(real, name)

    def Pa_OpenStream(self, made, into, *rest):
        kind = "out" if into == sd._ffi.NULL else "mic"
        self.opens += 1
        if kind == "out" and self.slow:
            time.sleep(self.slow)
        if self.fails == f"{kind} refused":
            return real.paInvalidDevice
        result = real.Pa_OpenStream(made, into, *rest)
        if result == 0:
            self.open[int(sd._ffi.cast("uintptr_t", made[0]))] = kind
        return result

    def Pa_StartStream(self, stream):
        kind = self.open[int(sd._ffi.cast("uintptr_t", stream))]
        return real.paInsufficientMemory if self.fails == f"{kind} not started" else real.Pa_StartStream(stream)

    def Pa_CloseStream(self, stream):
        self.open.pop(int(sd._ffi.cast("uintptr_t", stream)), None)
        return real.Pa_CloseStream(stream)

    def Pa_Terminate(self):
        result = real.Pa_Terminate()
        self.open.clear()
        return result


lib = sd._lib = Counting()
for name in ("Sound", "FileLoudness", "analysis", "attach", "open_downbeat", "above_normal", "decoder", "waveform_decoder", "report_filter"):
    setattr(start, name, mock.Mock())
start.chain_of = lambda: None
start.start_volume = lambda *_: lambda: None
start.devices = read_list
start.Sound.return_value.meter.return_value = None
root = next(each for each in Path(__file__).resolve().parents if (each / "filter").is_dir()) if WINDOWS else Path.cwd()
setup = start.SoundSetup(MIC, OUT, Path("ffmpeg"), root / "filter/abi/ring.layout.json", None, None, None)
BOTH = Devices((MIC,), (OUT,), MIC, OUT)
look = getattr(start, "_open_headphones_again", None)
if look is not None:
    from ritmelli.ports.sound_device import headphones

    headphones.HEADPHONES_AGAIN_S = 0


def asked(name):
    words = os.environ.get("CASES", "").split(",")
    return any(word in name for word in words)


def now():
    gc.collect()
    time.sleep(0.25)
    kinds = sorted(lib.open.values())
    return f"{kinds.count('mic')} mic {kinds.count('out')} out", handles()


def begin(watch_s=3600.0):
    watch.WATCH_S = watch_s
    return start.start(lambda _event: None, setup)


def ended():
    if start._opened is not None and start._opened.output is not None:
        start._opened.output._ended.set()


def look_once():
    ended()
    look(BOTH)


def reopen_once():
    try:
        start.reopen(MIC, OUT)
    except Exception as error:
        failures.add(f"{type(error).__name__}: {error}")


def tries(name, once, fails, again, watch_s=3600.0):
    """The app open, one warm-up try, then what is open after 1, 2 and 20 tries, after a try that works, and closed."""
    if not asked(name):
        return
    failures.clear()
    before = now()[1]
    stop = begin(watch_s)
    if now()[0] != "1 mic 1 out":
        raise SystemExit(f"INVALID: the app did not open its devices, {now()[0]}")
    lib.fails = fails
    once()
    first = now()
    row, done = [f"warm-up {first[0]}"], 0
    for goal in (1, 2, 20):
        while done < goal:
            once()
            done += 1
        streams, count = now()
        row.append(f"after {goal}: {streams}, handles {count - first[1]:+d}")
    lib.fails = None
    again()
    works = now()[0]
    if not lib.open or start._opened is None:
        works += " INVALID: nothing opened"
    stop()
    streams, count = now()
    print(f"{name:34} | {' | '.join(row)} | works again: {works} | app closed: {streams}, handles {count - before:+d}", flush=True)
    if failures:
        print(f"{'':34}   {'; '.join(sorted(failures))[:160]}", flush=True)
    sd._terminate()
    sd._initialize()


def cycles(name, in_the_middle):
    """The app opens its devices and closes, 1, 2 and 20 times. In the middle: while the look is in an open that takes
    0.2 s. Without it, this is the control: what a start and a close of the app leave by themselves."""
    if not asked(name):
        return
    begin(0.02)()
    row, done = [], 0
    first = now()[1]
    for goal in (1, 2, 20):
        while done < goal:
            stop = begin(0.02)
            time.sleep(0.05)
            if in_the_middle:
                lib.slow, before = 0.2, lib.opens
                ended()
                while lib.opens == before:
                    time.sleep(0.002)
            stop()
            lib.slow = 0.0
            done += 1
        streams, count = now()
        row.append(f"after {goal}: {streams}, handles {count - first:+d}")
    print(f"{name:34} | {' | '.join(row)}", flush=True)


def on_the_watch_thread():
    """The same looks, each one run by the thread of the watch, as in the app, and not by this one."""
    turn, done = threading.Semaphore(0), threading.Semaphore(0)

    def gated(listed):
        if turn.acquire(blocking=False):
            ended()
            look(listed)
            done.release()

    def once():
        turn.release()
        if not done.acquire(timeout=5):
            raise SystemExit("INVALID: the watch did not look")

    kept, start._open_headphones_again = start._open_headphones_again, gated
    tries("watch thread: the open is refused", once, "out refused", once, 0.02)
    tries("watch thread: opened, not started", once, "out not started", once, 0.02)
    tries("watch thread: each open works", once, None, once, 0.02)
    start._open_headphones_again = kept


def new_threads(name, work):
    """A thread that works and ends, 1, 2 and 20 times: what Windows keeps of a thread, and not of an open."""
    if not asked(name):
        return
    stop, row, done = begin(), [], 0

    def one():
        thread = threading.Thread(target=work)
        thread.start()
        thread.join()

    one()
    first = now()[1]
    for goal in (1, 2, 20):
        while done < goal:
            one()
            done += 1
        streams, count = now()
        row.append(f"after {goal}: {streams}, handles {count - first:+d}")
    stop()
    print(f"{name:34} | {' | '.join(row)}", flush=True)


def reopen_and_leave_com():
    reopen_once()
    if WINDOWS:
        ctypes.WinDLL("ole32").CoUninitialize()


def lists():
    if not asked("the list of devices read"):
        return
    read_list()
    first, row, done = now()[1], [], 0
    for goal in (1, 2, 20):
        while done < goal:
            read_list()
            done += 1
        row.append(f"after {goal}: handles {now()[1] - first:+d}")
    print(f"{'the list of devices read':34} | {' | '.join(row)}", flush=True)


def after_both_opened():
    """Both streams started, then the filter of the microphone cannot be read."""
    kept, start.target_of_mic = start.target_of_mic, mock.Mock(side_effect=OSError("no registry"))
    try:
        reopen_once()
    finally:
        start.target_of_mic = kept


failures = set()
print(f"side {sys.argv[1] if len(sys.argv) > 1 else 'this tree'}, sounddevice {sd.__version__}, {sd.get_portaudio_version()[1]}, look {look is not None}", flush=True)
begin()()
sd._terminate()
sd._initialize()
if look is not None:
    tries("look: the open is refused", look_once, "out refused", look_once)
    tries("look: opened and not started", look_once, "out not started", look_once)
    tries("look: each open works, then ends", look_once, None, look_once)
    if WINDOWS:
        holder = []

        def held_once():
            if not holder:
                child = subprocess.Popen([sys.executable, __file__, "hold", OUT], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
                holder.append(child)
                print(f"{'':34}   the other process: {child.stdout.readline().strip()}", flush=True)
            look_once()

        def let_go():
            holder[0].stdin.close()
            holder[0].wait()
            time.sleep(0.5)
            look_once()

        tries("look: held in exclusive mode", held_once, None, let_go)
    on_the_watch_thread()
    cycles("the app closes during the open", True)
cycles("control: the app opens and closes", False)
new_threads("new thread: reads the list, ends", read_list)
new_threads("new thread: reopens, ends", reopen_once)
new_threads("new thread: reopens, leaves COM", reopen_and_leave_com)
tries("reopen: the headphones refuse", reopen_once, "out refused", reopen_once)
tries("reopen: headphones not started", reopen_once, "out not started", reopen_once)
tries("reopen: the microphone refuses", reopen_once, "mic refused", reopen_once)
tries("reopen: microphone not started", reopen_once, "mic not started", reopen_once)
tries("reopen: started, then it fails", after_both_opened, None, reopen_once)
tries("reopen: each open works", reopen_once, None, reopen_once)
lists()
