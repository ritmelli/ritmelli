from dataclasses import replace

import pytest

from ritmelli.features.devices.on_device_list_changed import device_list_changed
from ritmelli.features.devices.on_devices_opened import devices_opened
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import State
from ritmelli.ports.sound_device.effects import (
    DeviceListChanged,
    DevicesOpened,
    OpenDevices,
)

BUDS = OpenDevices("Usb", "Buds", lane="devices.choose_headphones")
OPEN = DevicesState(
    "Usb",
    "Phones",
    inputs=("Mic", "Usb"),
    outputs=("Phones", "Buds"),
    list_read=True,
    list_reopens=1,
    choosing=BUDS.lane,
)


@pytest.mark.parametrize(
    ("lists", "again"),
    [
        ([("Mic",), ("Mic", "Usb")], (replace(BUDS, lane=None),)),
        ([(), ("Usb",)], (replace(BUDS, lane=None),)),
        ([("Mic",), ("Mic", "Usb"), ("Cable Out",)], ()),
        ([("MIC", "Usb")], ()),
    ],
)
def test_a_microphone_that_is_back_as_a_choice_opens_is_opened_again_by_its_answer(
    lists: list[tuple[str, ...]], again: tuple[OpenDevices, ...]
) -> None:
    state = State().put(OPEN)
    for inputs in lists:
        listed = DeviceListChanged(inputs, OPEN.outputs, None, None)
        state = device_list_changed(state, listed).state
    assert state[DevicesState].list_reopens == -len(again)
    mic = None if again else "Usb"
    answered = devices_opened(state, DevicesOpened(BUDS, mic, "Buds"))
    assert answered.effects[2:] == again


def test_a_list_during_a_choice_of_no_headphones_opens_nothing_more() -> None:
    listed = DeviceListChanged(OPEN.inputs, ("Speakers",), "Mic", "Speakers")
    waiting = device_list_changed(State().put(OPEN), listed)
    silent = replace(BUDS, headphones=None)
    answered = devices_opened(waiting.state, DevicesOpened(silent, "Usb", None))
    assert answered.effects[2:] == ()
