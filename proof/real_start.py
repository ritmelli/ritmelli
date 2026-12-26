import sys
import time
from pathlib import Path

import sounddevice as sd

from ritmelli import diagnostics
from ritmelli.ports.sound_device import run, start
from ritmelli.ports.sound_device.effects import OpenDevices

SECRET = "Microfone Secreto (USB)"

diagnostics.to_stderr()
print(f"code: {start.__file__}")
print(f"sounddevice {sd.__version__} from {sd.__file__}, {sd.get_portaudio_version()[1]}")
print("host apis:", [each["name"] for each in sd.query_hostapis()])
print("devices:", [(d["name"], d["hostapi"]) for d in sd.query_devices()])
posted = []
layout = Path("filter/abi/ring.layout.json").resolve()
setup = start.SoundSetup(SECRET, "default", Path("ffmpeg.exe"), layout, None, None, None)
stop = start.start(posted.append, setup)
if "again" in sys.argv:
    run.open_devices(OpenDevices(SECRET, "default"), posted.append)
    time.sleep(7)
stop()
for event in posted:
    print("event:", event)
