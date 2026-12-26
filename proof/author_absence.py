"""One absence of the microphone in use, over the real thread and the real lookup of run.py."""
import sys
import time

import winstand
from ritmelli.ports.win_volume import run
from ritmelli.ports.win_volume.effects import SetMicVolume
from ritmelli.ports.win_volume.run_test import fake_device, fake_enumerator

tree, mode, names, seconds = sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4])
A, B = "Mic A", "Mic B"
audio = run.core_audio()
device = fake_device(audio)
lists = []
refuse = []


class Mic:
    def __init__(self, level):
        self.level, self.here, self.written = level, True, []


mics = {A: Mic(0.5), B: Mic(0.5 if mode == "alike" else 0.625)}


class Endpoint(device):
    _com_interfaces_ = [audio.IMMDevice, audio.IPropertyStore, audio.IAudioEndpointVolume]

    def __init__(self, name, mic):
        device.__init__(self, "", name)
        self.mic = mic

    def check(self):
        if not self.mic.here:
            raise winstand.ReturnHRESULT(-2004287484, "gone")

    def Activate(self, iid, context, params):
        self.check()
        return self.QueryInterface(winstand.IUnknown)

    def SetMasterVolumeLevelScalar(self, this, level, context):
        self.check_low()
        self.mic.level = level
        self.mic.written.append(level)

    def check_low(self):
        self.check()
        if refuse:
            refuse.pop()
            raise winstand.ReturnHRESULT(-2147467259, "refused")

    def GetMasterVolumeLevelScalar(self):
        self.check()
        return self.mic.level


class Enumerator(fake_enumerator(audio, ())):
    def EnumAudioEndpoints(self, flow, mask):
        lists.append(time.monotonic())
        self.found = tuple(Endpoint(n, m) for n, m in mics.items() if m.here)
        return self.QueryInterface(audio.IMMDeviceCollection)


sys.modules["comtypes"].CoCreateInstance = lambda clsid, interface: Enumerator().QueryInterface(interface)
in_use = A
app = None
posted = []


def post(event):
    global app
    app = event.level
    posted.append(event.level)


def ask(level):
    global app
    app = level
    run.set_mic_volume(SetMicVolume(level), post)


start = time.monotonic()


def at(moment):
    time.sleep(max(0.0, start + 1 + moment - time.monotonic()))


def reopened(name):
    global in_use
    in_use = None
    time.sleep(0.09)
    in_use = name


stop = run.start_volume(lambda: in_use, post)
at(0)
mics[A].here = False
steps = {
    "half": [(seconds / 2, lambda: ask(0.75))],
    "windows": [(seconds / 2, lambda: ask(0.75))],
    "refused": [(seconds / 2, lambda: (ask(0.75), refuse.append(1)))],
    "none": [],
    "none-same": [],
    "two": [(seconds / 3, lambda: ask(0.75)), (2 * seconds / 3, lambda: ask(0.25))],
    "other": [(seconds / 3, lambda: ask(0.75)), (seconds / 2, lambda: reopened(B))],
    "alike": [(seconds / 3, lambda: ask(0.75)), (seconds / 2, lambda: reopened(B))],
}[mode]
if names == "leaves" and seconds > 10 and mode not in ("other", "alike"):
    steps.append((10, lambda: globals().update(in_use=None)))
for moment, step in sorted(steps, key=lambda each: each[0]):
    at(moment)
    step()
at(seconds)
if mode in ("other", "alike"):
    print(f"{tree:4} {mode:9} {names:6} {seconds:4} s, on B before A is back: app {app} windows B {mics[B].level} written B {mics[B].written}", flush=True)
if mode == "none":
    mics[A].level = 0.375
mics[A].here = True
away = len([each for each in lists if each > start + 1])
if names == "leaves":
    reopened(A)
elif in_use != A:
    in_use = A
at(seconds + 1.5)
before = len(lists)
if mode == "windows":
    mics[A].level = 0.3
at(seconds + 5)
stop()
apart = "APART" if app != mics[A].level else "together"
print(
    f"{tree:4} {mode:9} {names:6} {seconds:4} s: app {app} windows {mics[A].level} {apart};"
    f" written A {mics[A].written} B {mics[B].written}; posted {posted};"
    f" lists away {away}, once back {len(lists) - before}; alive {Enumerator.alive()}",
    flush=True,
)
