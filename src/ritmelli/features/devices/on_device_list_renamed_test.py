from dataclasses import replace

from ritmelli.features.devices.on_device_list_changed import device_list_changed
from ritmelli.features.devices.on_devices_opened import devices_opened
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import State
from ritmelli.ports.sound_device.effects import (
    DeviceListChanged,
    DevicesOpened,
    OpenDevices,
)

ONLY_MIC = DeviceListChanged(("Mic",), ("Phones",), "Mic", "Phones")
RENAMED = DeviceListChanged(("Mic", "USB"), ("Phones", "BUDS"), "Mic", "Phones")
CHOSEN = DevicesState(
    "Usb",
    "Buds",
    active_mic="Usb",
    active_headphones="Buds",
    inputs=("Mic", "Usb"),
    outputs=("Phones", "Buds"),
    default_input="Mic",
    default_output="Phones",
    list_read=True,
)


def test_a_list_that_writes_the_chosen_devices_in_other_capitals_opens_nothing() -> (
    None
):
    renamed = device_list_changed(State().put(CHOSEN), RENAMED)
    camera = replace(RENAMED, inputs=(*RENAMED.inputs, "Cam"))
    later = device_list_changed(renamed.state, camera)
    assert (renamed.effects, later.effects) == ((), ())


def test_the_chosen_devices_that_come_back_in_other_capitals_are_opened() -> None:
    away = device_list_changed(State().put(CHOSEN), ONLY_MIC)
    back = device_list_changed(away.state, RENAMED)
    assert away.effects == (OpenDevices("default", "default"),)
    assert back.effects == (OpenDevices("Usb", "Buds"),)


def test_a_choice_that_opens_in_the_capitals_of_a_newer_list_opens_nothing_more() -> (
    None
):
    choice = OpenDevices("Usb", "Buds", lane="devices.choose")
    choosing = replace(CHOSEN, choosing=choice.lane, list_reopens=1)
    listed = device_list_changed(State().put(choosing), RENAMED)
    answered = devices_opened(listed.state, DevicesOpened(choice, "USB", "BUDS"))
    opens = [each for each in answered.effects if isinstance(each, OpenDevices)]
    assert (listed.effects, opens) == ((), [])
