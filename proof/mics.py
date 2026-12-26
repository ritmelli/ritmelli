"""Seven microphones that do not exist, in the registry of a Windows runner that is thrown away: those of the fixture of
src/ritmelli/machine/aftermath/filter_state_test.py. As SYSTEM, since Windows lets no one else create one."""

import statistics
import sys
import time
import winreg
from pathlib import Path

from ritmelli.diagnostics import calls
from ritmelli.machine import mic_slots
from ritmelli.machine.aftermath import filter_state  # noqa: F401
from ritmelli.machine.aftermath.readers import Opening, readers
from ritmelli.machine.installed import CAPTURE_KEY, EFX, MFX_LIST, MFX_MODES, SAVED_KEY
from ritmelli.machine.mic_slots_test import ECHO_MFX, LAPTOP_EFX, MODES, OTHER_MFX

HKLM = winreg.HKEY_LOCAL_MACHINE
ECHO, OTHER = ({MFX_LIST: [each], MFX_MODES: MODES} for each in (ECHO_MFX, OTHER_MFX))
VENDOR = {EFX: LAPTOP_EFX}
SLOTS = [VENDOR, {}, VENDOR, ECHO, VENDOR | ECHO, VENDOR | ECHO, VENDOR | OTHER]
IDS = [f"{{5ec2e700-a906-4f42-83ac-2ab99649057{n}}}" for n in range(len(SLOTS))]
NAME = "Microfone Secreto (USB)"


def make() -> None:
    print("before:", len(mic_slots.microphones()), "microphones,", mic_slots.hosts_in_use(), "hosts in use")
    for n, (endpoint, slots) in enumerate(zip(IDS, SLOTS, strict=True)):
        base = rf"{CAPTURE_KEY}\{endpoint}"
        with winreg.CreateKeyEx(HKLM, base, 0, winreg.KEY_ALL_ACCESS) as key:
            winreg.SetValueEx(key, "DeviceState", 0, winreg.REG_DWORD, 1)
        with winreg.CreateKeyEx(HKLM, base + r"\Properties", 0, winreg.KEY_ALL_ACCESS) as key:
            winreg.SetValueEx(key, mic_slots.NAME, 0, winreg.REG_SZ, f"{NAME} {n}")
        with winreg.CreateKeyEx(HKLM, base + r"\FxProperties", 0, winreg.KEY_ALL_ACCESS) as key:
            for name, data in slots.items():
                kind = winreg.REG_MULTI_SZ if isinstance(data, list) else winreg.REG_SZ
                winreg.SetValueEx(key, name, 0, kind, data)
    for endpoint in IDS[1:]:
        mic_slots.put_on(endpoint)
    with winreg.CreateKeyEx(HKLM, rf"{CAPTURE_KEY}\{IDS[-1]}", 0, winreg.KEY_ALL_ACCESS) as key:
        winreg.SetValueEx(key, "DeviceState", 0, winreg.REG_DWORD, 2)
    secrets = [NAME, *IDS, ECHO_MFX, OTHER_MFX, LAPTOP_EFX]
    Path(__file__).with_name("secrets.txt").write_text("\n".join(secrets) + "\n", "utf-8")
    told, took = [], []
    calls._put = told.append
    app = Path(r"C:\Program Files\Ritmelli")
    for n in range(100):
        began = time.perf_counter()
        readers["filter_state"](Opening(app, n), None)
        took.append((time.perf_counter() - began) * 1000)
    print("now:", told[-1]["numbers"])
    print(f"100 reads of this registry and of the DLL, in ms: the first {took[0]:.2f}, median {statistics.median(took):.2f}, longest {max(took):.2f}")


def remove() -> None:
    for endpoint in IDS:
        mic_slots._delete_tree(rf"{CAPTURE_KEY}\{endpoint}")
        mic_slots._delete_tree(rf"{SAVED_KEY}\{endpoint}")
    mic_slots.forget_hosts()
    print("after:", len(mic_slots.microphones()), "microphones,", mic_slots.hosts_in_use(), "hosts in use")


{"make": make, "remove": remove}[sys.argv[1]]()
