from dataclasses import replace

import pytest

from ritmelli.features.devices.on_device_list_changed import device_list_changed
from ritmelli.features.devices.ops.answer_waiting import OPENING
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.sound_device.effects import DeviceListChanged, OpenDevices

CABLE = "CABLE Output"


@pytest.mark.parametrize(
    ("before", "after", "opens"),
    [
        (("Mic", "Usb", CABLE), ("Usb", CABLE), 1),
        (("Usb", CABLE), ("Mic", "Usb", CABLE), 1),
        (("Mic", "Usb", CABLE), ("Mic", CABLE), 0),
        (("Mic", CABLE), (CABLE,), 0),
        ((), (CABLE,), 0),
    ],
)
def test_with_a_cable_as_the_default_the_first_physical_microphone_is_followed(
    before: tuple[str, ...], after: tuple[str, ...], opens: int
) -> None:
    listed_before = DevicesState(inputs=before, default_input=CABLE, list_read=True)
    devices = replace(listed_before, active_mic=next(iter(before), None))
    listed = replace(devices, inputs=after, list_reopens=opens)
    listed = replace(listed, mics_waiting=(OPENING,) * opens)
    event = DeviceListChanged(after, (), CABLE, None)
    assert device_list_changed(State().put(devices), event) == Outcome(
        State().put(listed), effects=(OpenDevices("default", "default"),) * opens
    )
