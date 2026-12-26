from dataclasses import asdict, replace

import pytest

from ritmelli.features.devices.on_device_list_changed import device_list_changed
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import State
from ritmelli.ports.sound_device.effects import DeviceListChanged, OpenDevices

LISTED = DeviceListChanged(("Mic",), ("Buds", "Phones"), "Mic", "Phones")
NAMED_ONLY = replace(LISTED, outputs=("Buds",))
ON_BUDS = replace(LISTED, default_output="Buds")


@pytest.mark.parametrize(
    ("before", "active", "asked"),
    [
        (NAMED_ONLY, None, (OpenDevices("Mic", "default"),)),
        (NAMED_ONLY, "Phones", ()),
        (ON_BUDS, "Buds", (OpenDevices("Mic", "default"),)),
    ],
)
def test_a_default_output_opens_when_it_is_listed_or_moves_unless_it_already_plays(
    before: DeviceListChanged, active: str | None, asked: tuple[OpenDevices, ...]
) -> None:
    devices = DevicesState("Mic", "default", "Mic", active, **asdict(before))
    read = State().put(replace(devices, list_read=True))
    assert device_list_changed(read, LISTED).effects == asked
