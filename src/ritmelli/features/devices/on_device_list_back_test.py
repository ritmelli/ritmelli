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
    active_mic="Usb",
    active_headphones="Phones",
    inputs=("Mic", "Usb"),
    outputs=("Phones", "Buds"),
    list_read=True,
    list_reopens=1,
    choosing=BUDS.lane,
)


@pytest.mark.parametrize(
    ("lists", "again"),
    [
        ([("Mic",), ("Mic", "Usb")], [replace(BUDS, lane=None)]),
        ([(), ("Usb",)], [replace(BUDS, lane=None)]),
        ([("Mic",), ("Mic", "Usb"), ()], []),
        ([("MIC", "Usb")], []),
    ],
)
def test_a_microphone_that_is_back_as_a_choice_opens_is_opened_again_by_its_answer(
    lists: list[tuple[str, ...]], again: list[OpenDevices]
) -> None:
    state = State().put(OPEN)
    for inputs in lists:
        waiting = device_list_changed(
            state, DeviceListChanged(inputs, OPEN.outputs, None, None)
        )
        assert waiting.effects == ()
        state = waiting.state
    assert state[DevicesState].list_reopens == -len(again)
    answered = devices_opened(state, DevicesOpened(BUDS, "Usb", "Buds"))
    assert [each for each in answered.effects if isinstance(each, OpenDevices)] == again
