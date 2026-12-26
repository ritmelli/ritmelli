from dataclasses import asdict, replace

import pytest

from ritmelli.features.devices.on_device_list_changed import device_list_changed
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.sound_device.effects import DeviceListChanged, OpenDevices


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


def test_a_chosen_microphone_that_the_lists_write_in_another_case_is_not_opened_again() -> (
    None
):
    chosen = DevicesState("USB", "Phones", inputs=("Usb",), outputs=("Phones",))
    more = DeviceListChanged(("Usb", "Cam"), ("Phones",), None, None)
    listed = device_list_changed(State().put(replace(chosen, list_read=True)), more)
    assert listed.effects == ()
