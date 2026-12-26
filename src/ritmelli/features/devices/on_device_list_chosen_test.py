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
