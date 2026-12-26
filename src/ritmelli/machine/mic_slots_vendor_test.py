import pytest

from ritmelli.machine import mic_slots
from ritmelli.machine.installed import (
    CAPTURE_KEY,
    EFX,
    EFX_LIST,
    FILTER_CLSID,
    HOSTED,
    MFX,
    MFX_LIST,
    MFX_MODES,
    SAVED_KEY,
    SFX,
)
from ritmelli.machine.mic_slots_test import (
    ECHO_MFX,
    LAPTOP_EFX,
    MODES,
    Data,
    Registry,
)


def test_a_vendor_effect_counts_on_the_single_slot_on_the_list_and_inside_a_host(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A value of another type is no effect, and what Windows refuses is an error."""
    reg = Registry()
    monkeypatch.setattr(mic_slots, "winreg", reg, raising=False)
    slots: list[dict[str, Data]] = [
        {EFX: FILTER_CLSID.lower()},
        {EFX: LAPTOP_EFX},
        {MFX: ECHO_MFX, MFX_MODES: MODES},
        {EFX_LIST: [LAPTOP_EFX], MFX_LIST: [ECHO_MFX], MFX_MODES: MODES},
        {EFX_LIST: LAPTOP_EFX, MFX: 0},
        {EFX: [LAPTOP_EFX], MFX_LIST: 5},
        {EFX: "", SFX: LAPTOP_EFX},
        {EFX: LAPTOP_EFX, EFX_LIST: 0, MFX: 5, MFX_LIST: [ECHO_MFX]},
        {EFX: LAPTOP_EFX, EFX_LIST: [FILTER_CLSID], MFX_LIST: [FILTER_CLSID, ECHO_MFX]},
    ]
    names = [str(number) for number in range(len(slots))]
    for name, each in zip(names, slots, strict=True):
        reg.mic(each, name)
    none, both = (False, False), (True, True)
    vendor = [none, (True, False), (False, True), both, none, none, none, both, both]
    reg.opened.clear()
    assert [mic_slots.vendor_effects(name) for name in names] == vendor
    assert mic_slots.hosts_in_use() == 0
    assert reg.opened == {(0, reg.KEY_READ)}
    for name in names[:4]:
        mic_slots.put_on(name)
    assert [mic_slots.vendor_effects(name) for name in names] == vendor
    assert mic_slots.hosts_in_use() == 1
    assert mic_slots.vendor_effects("no such microphone") == (False, False)
    fx, saved = rf"hklm\{CAPTURE_KEY}\3\FxProperties", rf"hklm\{SAVED_KEY}"
    for refused in (fx, rf"{fx}\{MFX_LIST}", saved, rf"{saved}\{HOSTED}3"):
        reg.refused = {refused.lower()}
        with pytest.raises(PermissionError):
            assert mic_slots.vendor_effects("3") and mic_slots.hosts_in_use()
