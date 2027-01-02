from dataclasses import asdict, replace

import pytest

from ritmelli.features.devices.on_device_list_changed import device_list_changed
from ritmelli.features.devices.on_device_list_changed_test import BOTH_MOVED
from ritmelli.features.devices.ops.track_open import OPENING
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.sound_device.effects import DeviceListChanged, OpenDevices

FOLLOWS = ("default", "default")
ONLY_CABLE = DeviceListChanged(("Cable Out",), ("Buds",), "Cable Out", "Buds")
CABLES = DeviceListChanged(
    ("Cable Out", "", "Mic", "Usb"), ("Phones", "Cable In"), "Cable Out", "Cable In"
)
USB = DeviceListChanged(("Mic", "Usb"), ("Phones",), "Usb", "Phones")
BUDS = DeviceListChanged(("Cable Out", "Mic"), ("Phones", "Buds"), "Cable Out", "Buds")


@pytest.mark.parametrize(
    ("chosen", "opened", "listed", "asked"),
    [
        (FOLLOWS, ("Mic", "Phones"), USB, (OpenDevices("default", "default"),)),
        (FOLLOWS, ("Mic", "Phones"), BUDS, (OpenDevices("default", "default"),)),
        (
            ("Cable Out", "default"),
            ("Cable Out", None),
            ONLY_CABLE,
            (OpenDevices("Cable Out", "default"),),
        ),
        (FOLLOWS, ("Mic", "Phones"), ONLY_CABLE, (OpenDevices("default", "default"),)),
        (FOLLOWS, ("Mic", None), CABLES, ()),
        (("Mic", "Phones"), ("Mic", "Phones"), BOTH_MOVED, ()),
    ],
)
def test_the_first_list_opens_again_only_when_a_default_followed_is_not_what_is_open(
    chosen: tuple[str, str],
    opened: tuple[str | None, str | None],
    listed: DeviceListChanged,
    asked: tuple[OpenDevices, ...],
) -> None:
    started = DevicesState(*chosen, *opened)
    after = replace(started, **asdict(listed), list_read=True, list_reopens=len(asked))
    after = replace(after, mics_waiting=(OPENING,) * len(asked))
    assert device_list_changed(State().put(started), listed) == Outcome(
        State().put(after), effects=asked
    )
