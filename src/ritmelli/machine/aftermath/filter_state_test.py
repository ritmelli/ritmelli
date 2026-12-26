from pathlib import Path
from threading import Event

import pytest

from ritmelli.diagnostics.calls_test import Told
from ritmelli.machine import mic_slots
from ritmelli.machine.aftermath.readers import Opening
from ritmelli.machine.aftermath.start import Reading
from ritmelli.machine.dll_identity_test import DEBUG_ID, PDB, SIZE, STAMP, dll
from ritmelli.machine.installed import CAPTURE_KEY, EFX, MFX_LIST, MFX_MODES
from ritmelli.machine.mic_slots_test import (
    DWORD,
    ECHO_MFX,
    LAPTOP_EFX,
    MODES,
    OTHER_MFX,
    SZ,
    Data,
    Registry,
)

ECHO: dict[str, Data] = {MFX_LIST: [ECHO_MFX], MFX_MODES: MODES}
OTHER: dict[str, Data] = {MFX_LIST: [OTHER_MFX], MFX_MODES: MODES}
VENDOR_EFX: dict[str, Data] = {EFX: LAPTOP_EFX}
SECRET = "Microfone Secreto (USB)"
COUNTS = {
    "microphones": 6,
    "with_filter": 5,
    "with_vendor_efx": 4,
    "with_vendor_mfx": 3,
    "hosts": 2,
}


def opening(app: Path) -> Reading:
    """The app opens. Its caller says when each turn comes."""
    return Reading(app / "aftermath.json", Opening(app, Event()))


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The folder of the filter on a PC with six microphones, all but the first with
    the filter on, and one more that is disabled."""
    reg = Registry()
    monkeypatch.setattr(mic_slots, "winreg", reg, raising=False)
    both = VENDOR_EFX | ECHO
    slots: list[dict[str, Data]] = [
        VENDOR_EFX,
        {},
        VENDOR_EFX,
        ECHO,
        both,
        both,
        VENDOR_EFX | OTHER,
    ]
    names = [f"{SECRET} {number}" for number in range(len(slots))]
    for name, each in zip(names, slots, strict=True):
        reg.mic(each, name)
        props = reg.OpenKey("HKLM", rf"{CAPTURE_KEY}\{name}\Properties")
        reg.SetValueEx(props, mic_slots.NAME, 0, SZ, name)
    for name in names[1:]:
        mic_slots.put_on(name)
    last = reg.OpenKey("HKLM", rf"{CAPTURE_KEY}\{names[-1]}")
    reg.SetValueEx(last, "DeviceState", 0, DWORD, 2)
    made = tmp_path / "microfone"
    made.mkdir()
    return made


def test_each_opening_tells_once_the_dll_and_the_counts_of_the_active_microphones(
    tmp_path: Path, folder: Path, recorded: Told
) -> None:
    (folder / "micfx.dll").write_bytes(dll(PDB))
    for app in (opening(tmp_path), opening(tmp_path)):
        app.turn()
        app.turn()
    for told in recorded:
        del told["at"], told["up"]
    assert recorded == 2 * [
        {
            "process": "app",
            "kind": "reason",
            "opens": False,
            "code": "filter.installed",
            "numbers": {"stamp": STAMP, "size": SIZE, **COUNTS},
            "debug_id": DEBUG_ID,
        }
    ]
    kept = (tmp_path / "aftermath.json").read_text("utf-8")
    assert '{"filter_state": null}' in kept.splitlines()


def test_a_dll_that_is_missing_or_damaged_leaves_the_counts_and_a_refused_one_waits(
    tmp_path: Path, folder: Path, recorded: Told
) -> None:
    file, app = folder / "micfx.dll", opening(tmp_path)
    file.mkdir()
    app.turn()
    file.rmdir()
    app.turn()
    file.write_bytes(b"MZ")
    opening(tmp_path).turn()
    [refused, missing, damaged] = recorded
    assert refused["where"] == "aftermath.filter_state"
    assert missing["numbers"] == damaged["numbers"] == COUNTS
    assert "debug_id" not in missing | damaged


def test_an_app_with_no_folder_of_the_filter_tells_nothing_until_it_has_one(
    tmp_path: Path, folder: Path, recorded: Told
) -> None:
    folder.rmdir()
    app = opening(tmp_path)
    app.turn()
    assert recorded == []
    folder.mkdir()
    app.turn()
    assert [told["code"] for told in recorded] == ["filter.installed"]
