from dataclasses import asdict, replace

import pytest

from ritmelli.features.devices.on_device_list_changed import device_list_changed
from ritmelli.features.devices.on_devices_opened import devices_opened
from ritmelli.features.devices.ops.answer_waiting import OPENING
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.sound_device.effects import (
    DeviceListChanged,
    DevicesOpened,
    OpenDevices,
)


@pytest.mark.parametrize("headphones", ["Phones", ""])
def test_a_chosen_microphone_that_comes_after_a_list_with_no_device_is_opened(
    headphones: str,
) -> None:
    chosen = DevicesState("Mic", headphones, list_read=True)
    away = replace(chosen, reader_lost=True, reader_reopens=3)
    back = DeviceListChanged(("Mic",), ("Phones",), "Mic", "Phones")
    chosen = replace(chosen, mics_waiting=(OPENING,))
    assert device_list_changed(State().put(away), back) == Outcome(
        State().put(replace(chosen, **asdict(back), list_reopens=1)),
        effects=(OpenDevices("Mic", headphones or None),),
    )


def test_a_chosen_microphone_named_as_the_reserved_default_opens_when_it_comes() -> (
    None
):
    chosen = State().put(DevicesState("Default", "", list_read=True))
    back = DeviceListChanged(("Default",), (), "Default", None)
    assert device_list_changed(chosen, back).effects == (OpenDevices("Default", None),)


def test_headphones_on_the_default_in_place_of_a_name_follow_it_after_a_choice() -> (
    None
):
    lane = "devices.choose_mic"
    fell_back = DevicesState("Usb", "Buds", inputs=("Usb",), outputs=("Buds Pro",))
    before = State().put(replace(fell_back, choosing=lane, list_reopens=1))
    answer = DevicesOpened(OpenDevices("Usb", "default", lane=lane), "Usb", "Buds Pro")
    moved = DeviceListChanged(("Usb",), ("Phones", "Buds Pro"), "Usb", "Phones")
    after = device_list_changed(before, moved).state
    again = OpenDevices("Usb", "default")
    asked = [again in devices_opened(each, answer).effects for each in (before, after)]
    assert asked == [False, True]


@pytest.mark.parametrize(
    ("left", "mic", "headphones"),
    [(("Usb Pro",), "USB PRO", "Buds Pro"), (("Buds Pro",), "Usb Pro", "BUDS PRO")],
)
def test_a_device_open_in_place_of_the_one_chosen_that_leaves_opens_the_default(
    left: tuple[str], mic: str, headphones: str
) -> None:
    every = DeviceListChanged(
        ("Mic", "Usb Pro"), ("Phones", "Buds Pro"), "Mic", "Phones"
    )
    by_a_part = DevicesState("Usb", "Buds", **asdict(every), list_read=True)
    opened = replace(by_a_part, active_mic="Usb Pro", active_headphones="Buds Pro")
    renamed = replace(by_a_part, active_mic=mic, active_headphones=headphones)
    fewer = replace(
        every,
        inputs=tuple(each for each in every.inputs if each not in left),
        outputs=tuple(each for each in every.outputs if each not in left),
    )
    lists = [(opened, every), (opened, fewer), (renamed, fewer)]
    asked = [device_list_changed(State().put(each), now).effects for each, now in lists]
    assert asked == [(), *[(OpenDevices("default", "default"),)] * 2]
