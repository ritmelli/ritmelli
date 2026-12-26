import pytest

from ritmelli.machine import mic_slots
from ritmelli.machine.installed import (
    EFX,
    EFX_LIST,
    FILTER_CLSID,
    MFX,
    MFX_LIST,
    MFX_MODES,
    SFX,
)
from ritmelli.machine.mic_slots_test import (
    ECHO_MFX,
    LAPTOP_EFX,
    MODES,
    OTHER_MFX,
    OTHER_SFX,
    Data,
    Registry,
)


def test_a_vendor_effect_counts_on_the_single_slot_on_the_list_and_inside_a_host(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reg = Registry()
    monkeypatch.setattr(mic_slots, "winreg", reg, raising=False)
    slots: list[dict[str, Data]] = [
        {SFX: OTHER_SFX, EFX: FILTER_CLSID.lower()},
        {EFX: LAPTOP_EFX},
        {MFX: ECHO_MFX, MFX_MODES: MODES},
        {EFX_LIST: [LAPTOP_EFX], MFX_LIST: [OTHER_MFX], MFX_MODES: MODES},
    ]
    names = [str(number) for number in range(len(slots))]
    for name, each in zip(names, slots, strict=True):
        reg.mic(each, name)
    vendor = [(False, False), (True, False), (False, True), (True, True)]
    assert [mic_slots.vendor_effects(name) for name in names] == vendor
    assert mic_slots.hosts_in_use() == 0
    for name in names:
        mic_slots.put_on(name)
    assert [mic_slots.vendor_effects(name) for name in names] == vendor
    assert mic_slots.hosts_in_use() == 2
    assert mic_slots.vendor_effects("no such microphone") == (False, False)
