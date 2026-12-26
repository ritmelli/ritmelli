"""Beyond the card, on a Windows runner that is thrown away: the reader over the real winreg, with the seven microphones
of the fixture of src/ritmelli/machine/aftermath/filter_state_test.py in a key of their own. Windows lets no one, SYSTEM
included, create a microphone in its own key."""

import statistics
import subprocess
import sys
import tempfile
import time
import winreg
from pathlib import Path
from threading import Event

from ritmelli.diagnostics import calls
from ritmelli.machine import mic_slots
from ritmelli.machine.aftermath import filter_state
from ritmelli.machine.aftermath.readers import Opening, readers
from ritmelli.machine.dll_identity_test import DEBUG_ID, PDB, SIZE, STAMP, dll
from ritmelli.machine.installed import EFX, MFX_LIST, MFX_MODES
from ritmelli.machine.mic_slots_test import ECHO_MFX, LAPTOP_EFX, MODES, OTHER_MFX

HEAD = "63d83c7ba942c8811af7e12d5043204a39a6bf58"
subprocess.run(["git", "diff", "--quiet", HEAD, "HEAD", "--", ".", ":!proof", ":!tools/mutation/mutate.py"], check=True)
HKLM, OWN = winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\RitmelliProof"
mic_slots.CAPTURE_KEY, mic_slots.SAVED_KEY = rf"{OWN}\Capture", rf"{OWN}\Saved"
ECHO, OTHER = ({MFX_LIST: [each], MFX_MODES: MODES} for each in (ECHO_MFX, OTHER_MFX))
VENDOR = {EFX: LAPTOP_EFX}
SLOTS = [VENDOR, {}, VENDOR, ECHO, VENDOR | ECHO, VENDOR | ECHO, VENDOR | OTHER]
NAME = "Microfone Secreto (USB)"


def put(path: str, values: dict[str, object]) -> None:
    with winreg.CreateKeyEx(HKLM, rf"{OWN}\Capture\{path}", 0, winreg.KEY_ALL_ACCESS) as key:
        for name, data in values.items():
            kind = {list: winreg.REG_MULTI_SZ, str: winreg.REG_SZ, int: winreg.REG_DWORD}[type(data)]
            winreg.SetValueEx(key, name, 0, kind, data)


def mics(slots: list[dict[str, object]]) -> list[str]:
    ids = [f"{{5ec2e700-a906-4f42-83ac-2ab9964905{n:02x}}}" for n in range(len(slots))]
    for n, (each, fx) in enumerate(zip(ids, slots, strict=True)):
        put(each, {"DeviceState": 1})
        put(rf"{each}\Properties", {mic_slots.NAME: f"{NAME} {n}"})
        put(rf"{each}\FxProperties", fx)
    return ids


def reads(app: Path, what: str) -> str:
    told, took = [], []
    calls._put = told.append
    for _ in range(200):
        began = time.perf_counter()
        assert readers["filter_state"](Opening(app, Event()), None) is None
        took.append((time.perf_counter() - began) * 1000)
    assert len(told) == 200 and len({str(each["numbers"]) for each in told}) == 1
    assert (told[-1]["debug_id"], told[-1]["numbers"]["stamp"], told[-1]["numbers"]["size"]) == (DEBUG_ID, STAMP, SIZE)
    print(f"{what}: {told[-1]['numbers']}")
    print(f"   200 reads in ms: the first {took[0]:.2f}, median {statistics.median(took):.2f}, longest {max(took):.2f}", flush=True)
    return str(told)


app = Path(tempfile.mkdtemp())
(app / "microfone").mkdir()
(app / "microfone/micfx.dll").write_bytes(dll(PDB))
try:
    ids = mics(SLOTS)
    for each in ids[1:]:
        mic_slots.put_on(each)
    put(ids[-1], {"DeviceState": 2})
    said = reads(app, "the seven of the fixture")
    assert all(f"'{name}': {count}" in said for name, count in zip("microphones with_filter with_vendor_efx with_vendor_mfx hosts".split(), (6, 5, 4, 3, 2), strict=True)), said
    assert not any(secret.lower() in said.lower() for secret in (NAME, *ids, ECHO_MFX, OTHER_MFX, LAPTOP_EFX)), said
    mic_slots._delete_tree(OWN)
    for each in mics([VENDOR | ECHO] * 50):
        mic_slots.put_on(each)
    reads(app, "fifty, each with the filter, a vendor EFX and a vendor MFX")
    print("THE REAL WINREG: OK")
finally:
    mic_slots._delete_tree(OWN)
try:
    winreg.OpenKey(HKLM, OWN).Close()
    sys.exit("the key is still there")
except FileNotFoundError:
    print("the key of the proof is gone")
sys.exit(0)
