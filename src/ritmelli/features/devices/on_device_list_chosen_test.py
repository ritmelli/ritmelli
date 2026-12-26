from dataclasses import asdict, replace

import pytest

from ritmelli.features.devices.on_device_list_changed import device_list_changed
from ritmelli.features.devices.on_devices_opened import devices_opened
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
    assert device_list_changed(State().put(away), back) == Outcome(
        State().put(replace(chosen, **asdict(back), list_reopens=1)),
        effects=(OpenDevices("Mic", headphones or None),),
    )


def test_a_chosen_microphone_listed_in_another_case_is_not_opened_again() -> None:
    chosen = DevicesState("USB", "Phones", inputs=("Usb",), outputs=("Phones",))
    more = DeviceListChanged(("Usb", "Cam"), ("Phones",), None, None)
    listed = device_list_changed(State().put(replace(chosen, list_read=True)), more)
    assert listed.effects == ()


def test_only_a_list_after_the_choice_makes_its_answer_follow_a_default() -> None:
    lane = "devices.choose_mic"
    choosing = DevicesState(inputs=("Usb",), choosing=lane, list_reopens=1)
    answer = DevicesOpened(OpenDevices("Usb", "default", lane=lane), "Usb", "Phones")
    moved = DeviceListChanged(("Usb",), ("Phones", "Buds"), "Usb", "Buds")
    before, again = State().put(choosing), OpenDevices("Usb", "default")
    after = device_list_changed(before, moved).state
    asked = [again in devices_opened(each, answer).effects for each in (before, after)]
    assert asked == [False, True]
