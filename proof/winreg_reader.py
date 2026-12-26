"""Beyond the card, on a Windows runner that is thrown away: the reader over the real winreg, with the seven microphones
of the fixture of src/ritmelli/machine/aftermath/filter_state_test.py in a key of their own, that is deleted at the end.
One opening of the app, turn after turn, while Windows refuses a key and a value changes its type."""

import os
import subprocess
import sys
import tempfile
import winreg
from pathlib import Path
from threading import Event

from ritmelli.diagnostics import calls
from ritmelli.machine import mic_slots
from ritmelli.machine.aftermath.readers import Opening
from ritmelli.machine.aftermath.start import Reading
from ritmelli.machine.dll_identity_test import DEBUG_ID, PDB, SIZE, STAMP, dll
from ritmelli.machine.installed import EFX, MFX, MFX_LIST, MFX_MODES
from ritmelli.machine.mic_slots_test import ECHO_MFX, LAPTOP_EFX, MODES, OTHER_MFX

HKLM, OWN = winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\RitmelliProof"
CAPTURE, SAVED = rf"{OWN}\Capture", rf"{OWN}\Saved"
mic_slots.CAPTURE_KEY, mic_slots.SAVED_KEY = CAPTURE, SAVED
ECHO, OTHER = ({MFX_LIST: [each], MFX_MODES: MODES} for each in (ECHO_MFX, OTHER_MFX))
VENDOR = {EFX: LAPTOP_EFX}
SLOTS = [VENDOR, {}, VENDOR, ECHO, VENDOR | ECHO, VENDOR | ECHO, VENDOR | OTHER]
IDS = [f"{{5ec2e700-a906-4f42-83ac-2ab99649057{n}}}" for n in range(len(SLOTS))]
NAME = "Microfone Secreto (USB)"
WHOLE = {"microphones": 6, "with_filter": 5, "with_vendor_efx": 4, "with_vendor_mfx": 3, "hosts": 2}
EFFECTS = {"with_filter", "with_vendor_efx", "with_vendor_mfx"}
RULE = r"""
$ErrorActionPreference = 'Stop'
$rights = [Security.AccessControl.RegistryRights]'ChangePermissions, ReadPermissions'
$check = [Microsoft.Win32.RegistryKeyPermissionCheck]::ReadWriteSubTree
$key = [Microsoft.Win32.Registry]::LocalMachine.OpenSubKey('{path}', $check, $rights)
$acl = $key.GetAccessControl('Access')
$everyone = New-Object Security.Principal.SecurityIdentifier 'S-1-1-0'
$rule = New-Object Security.AccessControl.RegistryAccessRule($everyone, 'QueryValues', 'Deny')
$null = $acl.{act}($rule)
$key.SetAccessControl($acl)
"""


def refuse(path: str, on: bool) -> None:
    script = RULE.replace("{path}", path).replace("{act}", "AddAccessRule" if on else "RemoveAccessRule")
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True, env=os.environ)
    try:
        winreg.OpenKey(HKLM, path, 0, winreg.KEY_READ).Close()
        refused = False
    except PermissionError:
        refused = True
    assert refused is on, path


def put(path: str, values: dict[str, object]) -> None:
    with winreg.CreateKeyEx(HKLM, rf"{CAPTURE}\{path}", 0, winreg.KEY_ALL_ACCESS) as key:
        for name, data in values.items():
            kind = {list: winreg.REG_MULTI_SZ, str: winreg.REG_SZ, int: winreg.REG_DWORD}[type(data)]
            winreg.SetValueEx(key, name, 0, kind, data)


def without(*names: str) -> dict[str, int]:
    return {name: count for name, count in WHOLE.items() if name not in names}


folder = Path(tempfile.mkdtemp())
(folder / "microfone").mkdir()
(folder / "microfone/micfx.dll").write_bytes(dll(PDB))
told: list[dict[str, object]] = []
calls.record_with(told.append)
app = Reading(folder / "aftermath.json", Opening(folder, Event()))
fx = rf"{CAPTURE}\{IDS[1]}\FxProperties"


def turn(what: str, wanted: dict[str, int] | None) -> None:
    before = len(told)
    app.turn()
    new = [each["numbers"] for each in told[before:]]
    print(f"{what}: {new if new else 'tells nothing'}", flush=True)
    assert new == ([] if wanted is None else [{"stamp": STAMP, "size": SIZE, **wanted}]), (what, wanted, told[before:])


try:
    for n, (each, slots) in enumerate(zip(IDS, SLOTS, strict=True)):
        put(each, {"DeviceState": 1})
        put(rf"{each}\Properties", {mic_slots.NAME: f"{NAME} {n}"})
        put(rf"{each}\FxProperties", slots)
    for each in IDS[1:]:
        mic_slots.put_on(each)
    put(IDS[-1], {"DeviceState": 2})
    turn("the first turn", WHOLE)
    turn("an equal turn", None)
    refuse(fx, True)
    turn("Windows refuses FxProperties of one microphone", without(*EFFECTS))
    refuse(fx, False)
    turn("it can be read again", WHOLE)
    refuse(SAVED, True)
    turn("Windows refuses the key of the hosts", without("hosts"))
    refuse(SAVED, False)
    turn("it can be read again", WHOLE)
    put(rf"{IDS[1]}\FxProperties", {MFX: 0, MFX_LIST: ECHO_MFX})
    turn("a number on the single slot and a text on the list", None)
    put(rf"{IDS[1]}\FxProperties", {MFX_LIST: 5})
    turn("a number on the list", without("with_filter"))
    mic_slots.put_on(IDS[0])
    put(rf"{IDS[1]}\FxProperties", {MFX_LIST: []})
    turn("one microphone more is set up", WHOLE | {"with_filter": 6})
    said = f"{told}{(folder / 'aftermath.json').read_text('utf-8')}".lower()
    assert all(each["debug_id"] == DEBUG_ID and each["code"] == "filter.installed" for each in told)
    assert not any(secret.lower() in said for secret in (NAME, *IDS, ECHO_MFX, OTHER_MFX, LAPTOP_EFX)), said
    print("no name, no id of a microphone and no id of an effect is told or kept")
    print("THE REAL WINREG: OK")
finally:
    for path in (fx, SAVED):
        try:
            refuse(path, False)
        except Exception as error:
            print("the rule of", path.rsplit("\\", 1)[-1], "stays:", type(error).__name__)
    mic_slots._delete_tree(OWN)
try:
    winreg.OpenKey(HKLM, OWN).Close()
    sys.exit("the key is still there")
except FileNotFoundError:
    print("the key of the proof is gone")
