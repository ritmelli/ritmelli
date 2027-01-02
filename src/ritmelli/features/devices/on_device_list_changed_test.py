from dataclasses import astuple, replace

import pytest

from ritmelli.features.devices.on_device_list_changed import device_list_changed
from ritmelli.features.devices.ops.track_open import OPENING
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.sound_device.effects import DeviceListChanged, OpenDevices

NONE_YET = DeviceListChanged((), (), None, None)
NO_MIC = DeviceListChanged((), ("Phones",), None, "Phones")
NO_USB = DeviceListChanged(("Mic",), ("Phones",), None, "Phones")
DESK = DeviceListChanged(("Mic", "Usb"), ("Phones",), "Mic", "Phones")
NO_PHONES = DeviceListChanged(("Mic",), (), "Mic", None)
BOTH_MOVED = DeviceListChanged(("Mic", "Usb"), ("Phones", "Buds"), "Usb", "Buds")
ONLY_USB = replace(BOTH_MOVED, inputs=("Usb",))


def _listed(chosen: tuple[str, str], listed: DeviceListChanged, tries: int) -> State:
    read = listed != NONE_YET
    fields = astuple(listed)
    devices = DevicesState(*chosen, None, None, None, *fields, list_read=read)
    counted = replace(devices, list_reopens=tries, mics_waiting=(OPENING,) * tries)
    return State().put(counted)


@pytest.mark.parametrize(
    ("chosen", "before", "after", "opened"),
    [
        (("default", "default"), NONE_YET, DESK, ()),
        (("default", "default"), BOTH_MOVED, ONLY_USB, ()),
        (("default", "default"), NO_MIC, NO_USB, (OpenDevices("default", "default"),)),
        (("Mic", "default"), NO_PHONES, NO_USB, (OpenDevices("Mic", "default"),)),
        (("Mic", "Phones"), DESK, BOTH_MOVED, ()),
        (("Mic", "default"), NO_USB, NO_MIC, (OpenDevices("default", "default"),)),
    ],
)
def test_a_list_opens_again_when_a_chosen_device_or_a_default_followed_changes(
    chosen: tuple[str, str],
    before: DeviceListChanged,
    after: DeviceListChanged,
    opened: tuple[OpenDevices, ...],
) -> None:
    assert device_list_changed(_listed(chosen, before, 0), after) == Outcome(
        _listed(chosen, after, len(opened)), effects=opened
    )
