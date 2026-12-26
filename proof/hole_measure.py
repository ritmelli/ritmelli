"""How long one read of the filter reader holds another thread. Beside it runs a thread that wakes every 10 ms and keeps
the longest time between two wakes. Trials with the read and without it take turns, 200 of each, with one real read in
each trial that has one, at a moment drawn before the trial. The rule: the median of the longest hole with the read is at
most 2 ms above the one without. On Windows the read is over the real winreg, in a key of its own that is deleted at the
end; elsewhere it is over the Registry of mic_slots_test.py."""

import random
import statistics
import sys
import tempfile
import time
from pathlib import Path
from threading import Event, Thread

from ritmelli.diagnostics import calls
from ritmelli.machine import mic_slots
from ritmelli.machine.aftermath import filter_state  # noqa: F401
from ritmelli.machine.aftermath.readers import Opening, readers
from ritmelli.machine.dll_identity_test import PDB, dll
from ritmelli.machine.installed import EFX, MFX_LIST, MFX_MODES
from ritmelli.machine.mic_slots_test import DWORD, ECHO_MFX, LAPTOP_EFX, MODES, MULTI, SZ, Registry

TRIALS, WAKE_S, MOST_MS = 200, 0.010, 2.0
OWN = r"SOFTWARE\RitmelliProof"
mic_slots.CAPTURE_KEY, mic_slots.SAVED_KEY = rf"{OWN}\Capture", rf"{OWN}\Saved"
SLOTS = {EFX: LAPTOP_EFX, MFX_LIST: [ECHO_MFX], MFX_MODES: MODES}
if sys.platform == "win32":
    import winreg as reg
else:
    reg = mic_slots.winreg = Registry()


def put(path, values):
    with reg.CreateKeyEx(reg.HKEY_LOCAL_MACHINE, rf"{mic_slots.CAPTURE_KEY}\{path}", 0, reg.KEY_ALL_ACCESS) as key:
        for name, data in values.items():
            reg.SetValueEx(key, name, 0, {str: SZ, int: DWORD, list: MULTI}[type(data)], data)


def microphones(count):
    for n in range(count):
        name = f"{{5ec2e700-a906-4f42-83ac-2ab9964905{n:02x}}}"
        put(name, {"DeviceState": 1})
        put(rf"{name}\Properties", {mic_slots.NAME: f"Microfone Secreto (USB) {n}"})
        put(rf"{name}\FxProperties", SLOTS)
        mic_slots.put_on(name)


def trial(read, before_s):
    """The longest hole, and how long the read took, both in ms."""
    ended, longest, took = Event(), [0.0], 0.0

    def wakes():
        last = time.perf_counter()
        while not ended.is_set():
            time.sleep(WAKE_S)
            now = time.perf_counter()
            longest[0], last = max(longest[0], now - last), now

    beside = Thread(target=wakes)
    beside.start()
    time.sleep(before_s)
    if read:
        began = time.perf_counter()
        read()
        took = time.perf_counter() - began
    time.sleep(0.03)
    ended.set()
    beside.join()
    return longest[0] * 1000, took * 1000


def measured(count, app):
    told = []
    calls.record_with(told.append)
    microphones(count)
    opening, draw = Opening(app, Event()), random.Random(count)

    def read():
        readers["filter_state"](opening, None)

    read()
    wanted = {"microphones": count, "with_filter": count, "with_vendor_efx": count, "with_vendor_mfx": count, "hosts": 1}
    assert wanted.items() <= told[0]["numbers"].items(), told
    with_read, without, took = [], [], []
    for _ in range(TRIALS):
        before_s = 0.03 + draw.random() * WAKE_S
        hole, ran = trial(read, before_s)
        with_read.append(hole)
        took.append(ran)
        without.append(trial(None, before_s)[0])
    assert len(told) == 1, "an equal turn told again"
    more = statistics.median(with_read) - statistics.median(without)
    print(f"{count} microphones, {TRIALS} trials of each side, in ms:")
    print(f"   the longest hole with the read: median {statistics.median(with_read):.2f}, worst {max(with_read):.2f}")
    print(f"   the longest hole without it:    median {statistics.median(without):.2f}, worst {max(without):.2f}")
    print(f"   one read takes: median {statistics.median(took):.2f}, worst {max(took):.2f}")
    print(f"   the median with the read is {more:+.2f} from the one without: {'PASS' if more <= MOST_MS else 'FAIL'}")
    if reg is not sys.modules.get("winreg"):
        whole, inside = reg.EnumKey, [0.0]

        def timed(key, index):
            began = time.perf_counter()
            try:
                return whole(key, index)
            finally:
                inside[0] += time.perf_counter() - began

        reg.EnumKey = timed
        began = time.perf_counter()
        for _ in range(100):
            read()
        ran = time.perf_counter() - began
        del reg.EnumKey
        print(f"   of the read, {inside[0] / ran:.0%} is the EnumKey of the test Registry, which walks every key at each index", flush=True)
    return more <= MOST_MS


def forget():
    if sys.platform == "win32":
        mic_slots._delete_tree(OWN)
    else:
        reg.keys.clear()


print(f"{sys.platform}, Python {sys.version.split()[0]}")
folder = Path(tempfile.mkdtemp())
(folder / "microfone").mkdir()
(folder / "microfone/micfx.dll").write_bytes(dll(PDB))
passed = []
try:
    for count in (7, 50):
        forget()
        passed.append(measured(count, folder))
finally:
    forget()
if sys.platform == "win32":
    try:
        reg.OpenKey(reg.HKEY_LOCAL_MACHINE, OWN).Close()
        sys.exit("the key of the proof is still there")
    except FileNotFoundError:
        print("the key of the proof is gone")
sys.exit(not all(passed))
