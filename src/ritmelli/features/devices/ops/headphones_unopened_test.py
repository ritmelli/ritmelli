from dataclasses import asdict, replace

import pytest

from ritmelli.features.devices.on_device_list_changed import device_list_changed
from ritmelli.features.devices.on_devices_opened import devices_opened
from ritmelli.features.devices.on_waited import waited
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import State
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.ports.sound_device.effects import (
    DeviceListChanged,
    DevicesOpened,
    OpenDevices,
)

EMPTY = DevicesState(list_read=True)
HEADSET = DeviceListChanged(("Mic",), ("Phones",), "Mic", "Phones")
CABLE = replace(HEADSET, outputs=("Cable In",), default_output="Cable In")
UNLISTED = replace(HEADSET, outputs=("Buds",))
AGAIN = Wait(2.0, lane="devices.again")
ENDED = Waited(AGAIN, "2026-01-01T00:00:00+00:00")


def test_a_default_output_the_open_did_not_find_is_tried_again_up_to_three_opens() -> (
    None
):
    listed = device_list_changed(State().put(EMPTY), HEADSET)
    asked = (OpenDevices("default", "default"),)
    retried = (OpenDevices("default", "default", lane="devices.retry"),)
    after, opens, waits = listed, [listed.effects], list[object]()
    for _ in range(3):
        opened = after.effects[0]
        assert isinstance(opened, OpenDevices)
        without = devices_opened(after.state, DevicesOpened(opened, "Mic", None))
        waits.append(without.effects)
        after = waited(without.state, ENDED)
        opens.append(after.effects)
    assert opens[:3] == [asked, retried, retried]
    assert waits == [(AGAIN,), (AGAIN,), ()]


def test_headphones_that_open_on_a_new_try_end_the_tries() -> None:
    tried = replace(EMPTY, **asdict(HEADSET), active_mic="Mic", list_reopens=2)
    asked = OpenDevices("default", "default", lane="devices.retry")
    opened = devices_opened(State().put(tried), DevicesOpened(asked, "Mic", "Phones"))
    assert opened.effects == ()
    assert waited(opened.state, ENDED).effects == ()


@pytest.mark.parametrize(
    ("headphones", "listed"),
    [("", HEADSET), ("default", CABLE), ("default", UNLISTED)],
)
def test_an_open_with_no_headphones_to_find_is_not_tried_again(
    headphones: str, listed: DeviceListChanged
) -> None:
    devices = replace(EMPTY, chosen_headphones=headphones, **asdict(listed))
    asked = OpenDevices("default", headphones or None)
    opened = devices_opened(State().put(devices), DevicesOpened(asked, "Mic", None))
    assert opened.effects == ()
    assert waited(opened.state, ENDED).effects == ()


def test_a_choice_of_the_default_that_opens_no_headphones_is_tried_again() -> None:
    devices = replace(EMPTY, chosen_headphones="", **asdict(HEADSET), list_reopens=1)
    asked = OpenDevices("default", "default", lane="devices.choose_headphones")
    opened = devices_opened(State().put(devices), DevicesOpened(asked, "Mic", None))
    assert opened.effects[-1] == AGAIN
