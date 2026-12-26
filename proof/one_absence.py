"""One absence of the microphone in use, over the real start_volume, written by the verifier.

usage: one_absence.py <head|base> <mode> <steady|away> <seconds>
On Windows the calls pass through the real comtypes. On Linux winstand takes its place.
"""
import importlib.util
import json
import sys
import time
from pathlib import Path

if sys.platform != "win32":
    import winstand  # noqa: F401
from ritmelli.ports.win_volume import com

com.enter_com()
import comtypes  # noqa: E402

tree, mode, names, seconds = sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4])
if tree == "base":
    name = "ritmelli.ports.win_volume.run"
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name("base_run.py"))
    sys.modules[name] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sys.modules[name])
    sys.modules["ritmelli.ports.win_volume"].run = sys.modules[name]
from ritmelli.ports.win_volume import run  # noqa: E402
from ritmelli.ports.win_volume.effects import SetMicVolume  # noqa: E402
from ritmelli.ports.win_volume.run_test import fake_device, fake_enumerator  # noqa: E402

assert (Path(run.__file__).name == "base_run.py") == (tree == "base")
audio = run.core_audio()
named = fake_device(audio)
GONE, REFUSED = 0x88890004 - (1 << 32), 0x80004005 - (1 << 32)
began = time.monotonic()
back_at = None


class Mic:
    def __init__(self, level):
        self.level, self.here, self.refuse, self.tries, self.writes = level, True, 0, 0, []


first, second = Mic(0.5), Mic(0.5 if mode == "alike" else 0.625)
mics = {"First": first, "Second": second}
in_use, app, posted, lists = "First", None, [], []


class Endpoint(named):
    _com_interfaces_ = [audio.IMMDevice, audio.IPropertyStore, audio.IAudioEndpointVolume]

    def __init__(self, name, mic):
        named.__init__(self, "", name)
        self.mic = mic

    def Activate(self, iid, context, params):
        return self.QueryInterface(comtypes.IUnknown)

    def SetMasterVolumeLevelScalar(self, this, level, context):
        self.mic.tries += 1
        if not self.mic.here:
            raise comtypes.ReturnHRESULT(GONE, "gone")
        if self.mic.refuse:
            self.mic.refuse -= 1
            raise comtypes.ReturnHRESULT(REFUSED, "refused")
        self.mic.level = level
        self.mic.writes.append(level)

    def GetMasterVolumeLevelScalar(self):
        if not self.mic.here:
            raise comtypes.ReturnHRESULT(GONE, "gone")
        return self.mic.level


class Enumerator(fake_enumerator(audio, ())):
    def EnumAudioEndpoints(self, flow, mask):
        lists.append(time.monotonic())
        self.found = tuple(Endpoint(n, m) for n, m in mics.items() if m.here)
        return self.QueryInterface(audio.IMMDeviceCollection)


comtypes.CoCreateInstance = lambda clsid, interface: Enumerator().QueryInterface(interface)


def post(event):
    global app
    app = event.level
    posted.append(event.level)


def ask(level):
    global app
    app = level
    run.set_mic_volume(SetMicVolume(level), post)


def use(name):
    global in_use
    in_use = name


def leave():
    first.here = False


def back():
    first.here = True
    if in_use != "First":
        use("First")


def refuse_the_next():
    first.refuse = 1


half, third = seconds / 2, seconds / 3
steps = [(0, leave), (seconds, back)]
if names == "away":
    steps += [(0.6, lambda: use(None)) if mode not in ("other", "alike", "to-second") else (0.6, lambda: None)]
if mode in ("half", "windows-after", "refused"):
    steps += [(half, lambda: ask(0.75))]
if mode == "zero":
    steps += [(half, lambda: ask(0.0))]
if mode == "two":
    steps += [(third, lambda: ask(0.75)), (2 * third, lambda: ask(0.25))]
if mode == "moved":
    steps += [(half, lambda: setattr(first, "level", 0.375))]
if mode in ("other", "alike"):
    steps += [(third, lambda: ask(0.75)), (half, lambda: use("Second"))]
if mode == "to-second":
    steps += [(third, lambda: ask(0.75)), (half, lambda: use("Second")), (half + 1, lambda: ask(0.25))]
if mode == "refused":
    steps += [(seconds - 0.01, refuse_the_next)]
if mode == "windows-after":
    steps += [(seconds + 2, lambda: setattr(first, "level", 0.3125))]
at_return = {}
if mode in ("other", "alike", "to-second"):
    steps += [(seconds - 0.05, lambda: at_return.update(app=app, second=second.level, first_writes=[*first.writes], second_writes=[*second.writes]))]

stop = run.start_volume(lambda: in_use, post)
zero = time.monotonic() + 1
for moment, step in sorted(steps, key=lambda each: each[0]):
    time.sleep(max(0.0, zero + moment - time.monotonic()))
    step()
returned = zero + seconds
time.sleep(max(0.0, returned + 5 - time.monotonic()))
stop()
print(json.dumps({
    "tree": tree, "mode": mode, "names": names, "s": seconds,
    "app": app, "windows": first.level, "apart": app != first.level,
    "writes_first": first.writes, "tries_first": first.tries, "writes_second": second.writes,
    "posted": posted, "before_return": at_return,
    "lists_away": sum(zero <= each < returned for each in lists),
    "lists_back": sum(each >= returned for each in lists),
    "alive": Enumerator.alive(),
}), flush=True)
