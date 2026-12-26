"""On real Windows, with the sounddevice of the app and a virtual cable: does an output open again, with no
Pa_Terminate, after its stream ended by itself, while the stream of the microphone stays open?
What plays in "CABLE Input" is heard in "CABLE Output", so the microphone tells when the output really plays."""
import subprocess
import sys
import threading
import time

import numpy as np
import sounddevice as sd

from ritmelli.ports.win_volume.com import enter_com
from ritmelli.ports.win_volume.run import devices

RATE, BLOCK = 48000, 480
OUT, MIC = "CABLE Input", "CABLE Output"
SHARED = {"samplerate": RATE, "blocksize": BLOCK, "dtype": "float32"}


def shell(line):
    done = subprocess.run(["powershell", "-NoProfile", "-Command", line], capture_output=True, text=True)
    return (done.stdout + done.stderr).strip()


def index(name, kind):
    api = next(i for i, each in enumerate(sd.query_hostapis()) if "WASAPI" in each["name"])
    return next(i for i, d in enumerate(sd.query_devices()) if d["hostapi"] == api and name in d["name"] and d[f"max_{kind}_channels"] > 0)


def hold(seconds):
    enter_com()
    at = index(OUT, "output")
    for dtype in ("int16", "int24", "int32", "float32"):
        for rate in (48000, 44100):
            try:
                with sd.OutputStream(device=at, channels=2, samplerate=rate, dtype=dtype, extra_settings=sd.WasapiSettings(exclusive=True)):
                    print(f"HELD {dtype} {rate}", flush=True)
                    time.sleep(seconds)
                return
            except sd.PortAudioError as error:
                print(f"no {dtype} {rate}: {error}", flush=True)


class Rig:
    def __init__(self):
        self.began, self.lines, self.heard, self.n = time.monotonic(), [], [], 0
        settings = sd.WasapiSettings(auto_convert=True)
        self.at = index(OUT, "output")
        mic_at = index(MIC, "input")
        self.mic_ended = threading.Event()
        channels = sd.query_devices(mic_at)["max_input_channels"]
        self.mic = sd.InputStream(device=mic_at, channels=channels, callback=self.from_mic, finished_callback=self.mic_ended.set, extra_settings=settings, **SHARED)
        self.mic.start()
        self.out = None
        self.open()

    def now(self):
        return time.monotonic() - self.began

    def say(self, text):
        print(f"  {self.now():6.2f} s  {text}", flush=True)

    def from_mic(self, indata, *_):
        self.heard.append((self.now(), float(np.sqrt(np.mean(indata**2)))))

    def open(self):
        if self.out is not None:
            self.out.close()
            self.out = None
        ended, t0 = threading.Event(), time.perf_counter()

        def play(outdata, frames, *_):
            phase = (self.n + np.arange(frames)) * 2 * np.pi * 440 / RATE
            outdata[:] = (0.3 * np.sin(phase))[:, None]
            self.n += frames

        def over():
            ended.set()
            self.say("finished_callback of the output")

        try:
            out = sd.OutputStream(device=self.at, channels=2, callback=play, finished_callback=over, extra_settings=sd.WasapiSettings(auto_convert=True), **SHARED)
            out.start()
        except sd.PortAudioError as error:
            self.say(f"open refused in {1000 * (time.perf_counter() - t0):.0f} ms: {error}")
            return False
        self.out, self.ended = out, ended
        self.say(f"open worked in {1000 * (time.perf_counter() - t0):.0f} ms")
        return True

    def until_open(self, seconds, every=1.0):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if self.open():
                return True
            time.sleep(every)
        return False

    def report(self):
        time.sleep(1.5)
        loud = [at for at, rms in self.heard if rms > 0.01]
        last = self.now()
        edges = [0.0, *loud, last]
        gaps = [(round(a, 2), round(b, 2)) for a, b in zip(edges, edges[1:]) if b - a > 0.2]
        times = [at for at, _ in self.heard]
        widest = max((b - a, a) for a, b in zip(times, times[1:]))
        self.say(f"microphone: stream ended {self.mic_ended.is_set()}, active {self.mic.active}, last block {last - times[-1]:.2f} s ago, widest gap between blocks {1000 * widest[0]:.0f} ms at {widest[1]:.2f} s")
        self.say(f"silent (heard through the cable): {gaps}")
        self.say(f"plays again: {bool(loud) and last - loud[-1] < 0.2}")
        if self.out is not None:
            self.out.close()
        self.mic.close()
        sd._terminate()
        sd._initialize()


def wait_end(rig, seconds=6):
    if not rig.ended.wait(seconds):
        rig.say(f"the output did not end in {seconds} s, active {rig.out.active}")
        return False
    return True


def endpoint_off(rig, off):
    """Only the headphones leave: their endpoint is disabled and enabled."""
    rig.say(f"disable: {shell(f'Disable-PnpDevice -InstanceId \"{RENDER}\" -Confirm:$false')}")
    rig.say(f"list: {devices().outputs}")
    wait_end(rig)
    rig.open()
    time.sleep(off)
    rig.say(f"enable: {shell(f'Enable-PnpDevice -InstanceId \"{RENDER}\" -Confirm:$false')}")
    rig.say(f"list: {devices().outputs}")
    rig.until_open(12)


def cable_off(rig, off):
    """The whole sound card leaves and comes back, as a USB headset does: both endpoints go."""
    line = f'Disable-PnpDevice -InstanceId "{CARD}" -Confirm:$false; Start-Sleep -Milliseconds {int(off * 1000)}; Enable-PnpDevice -InstanceId "{CARD}" -Confirm:$false'
    rig.say(f"card off and on: {shell(line)}")
    rig.say(f"list: {devices().inputs} {devices().outputs}")
    wait_end(rig)
    rig.until_open(12)


def taken(rig, seconds):
    """Another program takes the headphones in exclusive mode."""
    child = subprocess.Popen([sys.executable, __file__, "hold", str(seconds)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for line in child.stdout:
        rig.say(f"the other program: {line.strip()}")
        if line.startswith("HELD"):
            break
    wait_end(rig)
    rig.say(f"list: {devices().outputs}")
    rig.until_open(seconds + 6)
    child.wait()


def service(rig, _):
    """The audio service restarts, as in the microphone setup."""
    rig.say(f"restart: {shell('Restart-Service audiosrv -Force')}")
    wait_end(rig)
    rig.until_open(12)


if sys.argv[1:2] == ["hold"]:
    hold(float(sys.argv[2]))
    sys.exit()

enter_com()
print(sd.__version__, sd.get_portaudio_version()[1])
print(devices())
RENDER = shell("(Get-PnpDevice -Class AudioEndpoint -PresentOnly | Where-Object { $_.FriendlyName -like 'CABLE Input*' -and $_.InstanceId -like '*{0.0.0.*' }).InstanceId")
CARD = shell("(Get-PnpDevice -Class MEDIA -PresentOnly | Where-Object { $_.HardwareID -contains 'VBAudioVACWDM' }).InstanceId")
print("render endpoint:", RENDER, "card:", CARD, flush=True)
for name, act, amount in (
    ("only the headphones leave, 0 s", endpoint_off, 0),
    ("only the headphones leave, 4 s", endpoint_off, 4),
    ("taken by another program for 5 s", taken, 5),
    ("taken by another program for 5 s, again", taken, 5),
    ("the whole card leaves for 0.3 s", cable_off, 0.3),
    ("the whole card leaves for 4 s", cable_off, 4),
    ("the audio service restarts", service, 0),
):
    print(f"\n## {name}", flush=True)
    try:
        rig = Rig()
        time.sleep(2)
        act(rig, amount)
        rig.report()
    except Exception as error:
        print(f"  CRASHED {type(error).__name__}: {error}", flush=True)
        sd._terminate()
        sd._initialize()
