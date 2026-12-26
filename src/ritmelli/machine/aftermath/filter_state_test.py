from pathlib import Path
from threading import Event

import pytest

from ritmelli.diagnostics.calls_test import Told
from ritmelli.machine import mic_slots
from ritmelli.machine.aftermath.readers import Opening
from ritmelli.machine.aftermath.start import Reading
from ritmelli.machine.dll_identity_test import DEBUG_ID, PDB, SIZE, STAMP, dll
from ritmelli.machine.installed import CAPTURE_KEY, EFX, MFX_LIST, MFX_MODES, SAVED_KEY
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
from ritmelli.reports.allowlist import Kept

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
def reg(monkeypatch: pytest.MonkeyPatch) -> Registry:
    fake = Registry()
    monkeypatch.setattr(mic_slots, "winreg", fake, raising=False)
    return fake


@pytest.fixture
def folder(tmp_path: Path, reg: Registry) -> Path:
    """The folder of the filter on a PC with six microphones, all but the first with
    the filter on, and one more that is disabled."""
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


def test_each_opening_tells_what_stays_equal_once_and_a_report_gets_only_the_counts(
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
    told, code = recorded[0], "filter.installed"
    out = {"process": "app", "kind": "reason", "code": code, "numbers": COUNTS}
    assert Kept.of_record(told).fields == out
    counted = Kept.of_counted({code: (2, told["numbers"])}).fields
    assert counted == {code: {"times": 2, "numbers": COUNTS}}


def test_the_next_turn_tells_each_change_also_one_back_from_the_middle_of_a_setup(
    tmp_path: Path, folder: Path, reg: Registry, recorded: Told
) -> None:
    app, first, delete = opening(tmp_path), f"{SECRET} 0", reg.DeleteValue

    def read_after(key: str, name: str) -> None:
        delete(key, name)
        app.turn()

    app.turn()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(reg, "DeleteValue", read_after)
        mic_slots.put_on(first)
    app.turn()
    app.turn()
    mic_slots.give_back(first)
    app.turn()
    for number in range(7):
        key = reg.OpenKey("HKLM", rf"{CAPTURE_KEY}\{SECRET} {number}")
        reg.SetValueEx(key, "DeviceState", 0, DWORD, 2)
    reg.DeleteValue(reg.OpenKey("HKLM", SAVED_KEY), f"{mic_slots.HOSTED}1")
    app.turn()
    other = dll(PDB).replace(b"\x33\x22\x11\x00", bytes(4))
    for built in (dll(PDB), other, dll()):
        (folder / "micfx.dll").write_bytes(built)
        app.turn()
    after, inactive = COUNTS | {"with_filter": 6}, dict.fromkeys(COUNTS, 0)
    middle, one_host = after | {"with_vendor_efx": 3}, inactive | {"hosts": 1}
    counts = [told["numbers"] for told in recorded[:5]]
    assert counts == [COUNTS, middle, after, COUNTS, one_host]
    ids = [(told["numbers"]["size"], told.get("debug_id")) for told in recorded[5:]]
    assert ids == [(SIZE, each) for each in (DEBUG_ID, f"00000000{DEBUG_ID[8:]}", None)]


def test_a_count_that_windows_refuses_is_left_out_until_it_can_be_read(
    tmp_path: Path, folder: Path, reg: Registry, recorded: Told
) -> None:
    app, saved = opening(tmp_path), rf"hklm\{SAVED_KEY}".lower()
    fx = rf"hklm\{CAPTURE_KEY}\{SECRET} 1\FxProperties".lower()
    for refused in ({fx, saved}, {fx}, set[str](), {saved}, set[str]()):
        reg.refused = refused
        app.turn()
    reg.SetValueEx(fx, MFX_LIST, 0, DWORD, 5)
    app.turn()
    told = [each["numbers"] for each in recorded]
    assert all(each.items() <= COUNTS.items() for each in told)
    effects, hosts = {"with_filter", "with_vendor_efx", "with_vendor_mfx"}, {"hosts"}
    left_out = [COUNTS.keys() - each for each in told]
    assert left_out == [effects | hosts, effects, set(), hosts, set(), {"with_filter"}]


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
