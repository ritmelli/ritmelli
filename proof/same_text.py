import os
import sys
import threading
import types
from pathlib import Path

SECRET = "Microfone Secreto (USB)"


class OnlyACable(types.ModuleType):
    def query_hostapis(self):
        defaults = {"default_input_device": -1, "default_output_device": -1}
        return [{"name": "MME"}, {"name": "Windows WASAPI", **defaults}]

    def query_devices(self):
        cable = "CABLE Output (VB-Audio Virtual Cable)"
        return [
            {
                "name": cable,
                "hostapi": 1,
                "max_input_channels": 2,
                "max_output_channels": 0,
            }
        ]

    def _terminate(self):
        pass

    _initialize = _terminate


sys.modules["sounddevice"] = OnlyACable("sounddevice")

from ritmelli import diagnostics
from ritmelli.ports.onnx import downbeat
from ritmelli.ports.sound_device import run, start
from ritmelli.ports.sound_device.effects import (
    CheckDevices,
    DevicesFailed,
    DevicesNotOpened,
    OpenDevices,
)

if "told" in sys.argv:
    diagnostics.to_stderr()

LAYOUT = Path("filter/abi/ring.layout.json").resolve()


def said(title, posted):
    shown = [e for e in posted if isinstance(e, DevicesFailed | DevicesNotOpened)]
    for event in shown:
        print(f"{title}: {type(event).__name__}: {event.reason}", flush=True)


for mic in (SECRET, "default"):
    posted = []
    setup = start.SoundSetup(
        mic, "default", Path("ffmpeg.exe"), LAYOUT, None, None, None
    )
    stop = start.start(posted.append, setup)
    run.open_devices(OpenDevices(mic, "default"), posted.append)
    stop()
    said(mic, posted)


def checked(title):
    before, posted = set(threading.enumerate()), []
    print(f"{title}:", flush=True)
    run.check_devices(CheckDevices(only_recorded=False), posted.append)
    for thread in set(threading.enumerate()) - before:
        thread.join(30)
    print(f"  events: {posted}", flush=True)


run.CHECK_MAX_S = 0.01
checked("a real child past its limit")


def answers(out):
    def ran(_argv, _timeout):
        if isinstance(out, Exception):
            raise out
        return 1, out

    return ran


for title, out in (
    ("no output", ""),
    ("a traceback", f"Traceback (most recent call last):\nOSError: {SECRET}\n"),
    ("an error with the name", OSError(5, "Access is denied", SECRET)),
):
    run.run = answers(out)
    checked(title)

folder = Path(os.environ["RUNNER_TEMP"]) / SECRET
folder.mkdir(exist_ok=True)
model = folder / "downbeat.onnx"
model.write_bytes(b"this is not a model")
print("a damaged model:", downbeat.open_downbeat(model), flush=True)
