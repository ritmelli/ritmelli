"""On real Windows, with the code of the app: the watch, the list of Windows, open_devices and the recovery of the
headphones, on a virtual cable. What plays in its "Speakers" is heard in "CABLE Output", so the voice that open_devices
reads tells when the headphones really play. It counts the handles of the process too. About a minute and a half in all.

Usage: python headphones_measure.py   (needs reopen_measure.py next to it, for the other program that takes the card)"""
import ctypes
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import sounddevice as sd

from ritmelli.diagnostics.calls import record_with
from ritmelli.audio.messages import BLOCK, RATE
from ritmelli.ports.sound_device import start, wasapi
from ritmelli.ports.sound_device.watch import watch
from ritmelli.ports.win_volume.com import enter_com
from ritmelli.ports.win_volume.run import devices

OUT, MIC = "Speakers (VB-Audio Virtual Cable)", "CABLE Output (VB-Audio Virtual Cable)"
BEGAN = time.monotonic()


def say(text):
    print(f"  {time.monotonic() - BEGAN:6.2f} s  {text}", flush=True)


def shell(line):
    done = subprocess.run(["powershell", "-NoProfile", "-Command", line], capture_output=True, text=True)
    return (done.stdout + done.stderr).strip()


def handles():
    kernel = ctypes.WinDLL("kernel32")
    kernel.GetCurrentProcess.restype, count = ctypes.c_void_p, ctypes.c_ulong()
    time.sleep(0.3)
    kernel.GetProcessHandleCount(ctypes.c_void_p(kernel.GetCurrentProcess()), ctypes.byref(count))
    return count.value


def told(record):
    say(f"record: {record['where']} opens={record['opens']} {record['fault']['type']}")


def play(opened, stop, heard):
    """The sound of the app: a tone into the headphones at the pace of the clock, and the voice out."""
    device, n, due = opened.device, 0, time.perf_counter()
    while not stop.is_set():
        phase = (n + np.arange(BLOCK)) * 2 * np.pi * 440 / RATE
        device.headphones(np.repeat((0.3 * np.sin(phase)).astype(np.float32)[:, None], 2, axis=1))
        n += BLOCK
        while (block := device.voice()) is not None:
            heard.append((time.monotonic(), float(np.sqrt(np.mean(block**2)))))
        due += BLOCK / RATE
        time.sleep(max(0.0, due - time.perf_counter()))


def shown(on):
    """What the sound panel of Windows does to turn a device off and on: its streams end, and it leaves the list."""
    from comtypes import GUID, STDMETHOD, CoCreateInstance, IUnknown

    class PolicyConfig(IUnknown):
        _iid_ = GUID("{f8679f50-850a-41cf-9c72-430f290290c8}")
        _methods_ = [STDMETHOD(ctypes.HRESULT, f"Other{n}") for n in range(11)] + [
            STDMETHOD(ctypes.HRESULT, "SetEndpointVisibility", [ctypes.c_wchar_p, ctypes.c_int])
        ]

    policy = CoCreateInstance(GUID("{870af99c-171d-4f9e-af0d-e63df40c2bc9}"), PolicyConfig)
    policy.SetEndpointVisibility(RENDER.split("\\")[-1], int(on))


def endpoint(seconds):
    shown(False)
    say(f"the headphones are off, list {devices().outputs}")
    time.sleep(seconds)
    shown(True)
    say(f"the headphones are on, list {devices().outputs}")


def card(seconds):
    for action in ("disable", "enable"):
        done = subprocess.run(["pnputil", f"/{action}-device", CARD], capture_output=True, text=True)
        say(f"{action} the card: {' '.join(done.stdout.split())[-160:]}, list {devices()[:2]}")
        time.sleep(seconds)


def taken(seconds):
    other = subprocess.run([sys.executable, str(Path(__file__).with_name("reopen_measure.py")), "hold", str(seconds)], capture_output=True, text=True)
    say(f"the other program is done: {other.stdout.strip()} {other.stderr.strip()[-300:]}")


enter_com()
record_with(told)
print(sd.__version__, sd.get_portaudio_version()[1], devices(), flush=True)
RENDER = shell("(Get-PnpDevice -Class AudioEndpoint -PresentOnly | Where-Object { $_.FriendlyName -like 'Speakers (VB-Audio*' -and $_.InstanceId -like '*{0.0.0.*' }).InstanceId")
CARD = shell("(Get-PnpDevice -Class MEDIA -PresentOnly | Where-Object { $_.HardwareID -contains 'VBAudioVACWDM' }).InstanceId")

def measure(act, seconds):
    closed = handles()
    opened = start._opened = wasapi.open_devices(sd, MIC, OUT, 8)
    stop, heard = threading.Event(), []
    sound = threading.Thread(target=play, args=(opened, stop, heard), daemon=True)
    sound.start()
    stop_watch = watch(devices, lambda listed: say(f"list: {listed.inputs} {listed.outputs}"), start._open_headphones_again)
    time.sleep(2.5)
    playing = handles()
    at = time.monotonic()
    act(seconds)
    done = time.monotonic()
    time.sleep(8)
    played = opened.device._played
    time.sleep(1)
    played = opened.device._played - played
    end = time.monotonic()
    again = handles()
    stop_watch()
    queued = opened.device._written - opened.device._played
    stop.set()
    sound.join()
    loud = [each for each, rms in heard if rms > 0.01]
    edges = [at, *[each for each in loud if each > at], end]
    gaps = [(round(a - at, 2), round(b - at, 2)) for a, b in zip(edges, edges[1:]) if b - a > 0.2]
    times = [each for each, _ in heard]
    widest = max((b - a for a, b in zip(times, times[1:])), default=0)
    say(f"the act took {done - at:.2f} s; the headphones silent {gaps}; playing at the end {bool(loud) and end - loud[-1] < 0.3}, blocks queued {queued}, blocks the new stream took in the last second {played}")
    say(f"microphone: last block {end - times[-1]:.2f} s before the end, widest gap {1000 * widest:.0f} ms")
    start._opened = None
    opened.close()
    sound = None
    say(f"handles: {closed} before the open, {playing} playing, {again} playing again after the act, {handles()} closed")
    sd._terminate()
    sd._initialize()


for name, act, seconds in (
    ("a first turn, to load what Windows loads once", endpoint, 0.3),
    ("control: nothing happens", time.sleep, 0.3),
    ("the headphones leave for less than a look", endpoint, 0.3),
    ("the same again", endpoint, 0.3),
    ("the headphones leave for 5 s", endpoint, 5),
    ("another program takes them for 7 s", taken, 7),
    ("the whole card leaves", card, 0.3),
):
    print(f"\n## {name}", flush=True)
    BEGAN = time.monotonic()
    try:
        measure(act, seconds)
    except Exception as error:
        print(f"  CRASHED {type(error).__name__}: {error}", flush=True)
