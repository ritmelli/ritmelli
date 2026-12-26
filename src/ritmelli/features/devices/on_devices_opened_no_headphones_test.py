from dataclasses import asdict, replace

import pytest

from ritmelli.features.devices.choose_devices import ChooseDevices
from ritmelli.features.devices.on_device_list_changed import device_list_changed
from ritmelli.features.devices.on_devices_opened import devices_opened
from ritmelli.features.devices.on_waited import waited
from ritmelli.features.devices.on_waited_test import ENDED
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.devices.tuning import LIST_TRIES
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import State
from ritmelli.ports.sound_device.effects import (
    DeviceListChanged,
    DevicesOpened,
    OpenDevices,
)

EMPTY = DevicesState(list_read=True)
HEADSET = DeviceListChanged(("Mic",), ("Phones",), "Mic", "Phones")
CABLE = replace(HEADSET, outputs=("Cable In",), default_output="Cable In")
UNLISTED = replace(HEADSET, outputs=("Buds",))


def test_a_default_output_the_open_did_not_find_is_tried_again_up_to_the_limit() -> (
    None
):
    chosen_away = State().put(replace(EMPTY, chosen_headphones="Buds"))
    after = device_list_changed(chosen_away, HEADSET)
    asked = (OpenDevices("default", "default"),)
    retried = (OpenDevices("default", "default", lane="devices.retry"),)
    opens, waits, tries = [after.effects], list[object](), int(LIST_TRIES)
    for _ in range(tries):
        opened = after.effects[0]
        assert isinstance(opened, OpenDevices)
        without = devices_opened(after.state, DevicesOpened(opened, "Mic", None))
        waits.append(without.effects)
        assert "devices.missing" in str(without.state[PlaybackState].error)
        after = waited(without.state, ENDED)
        opens.append(after.effects)
    assert opens[:tries] == [asked, *[retried] * (tries - 1)]
    assert waits == [*[(ENDED.of,)] * (tries - 1), ()]


def test_headphones_that_open_on_a_new_try_end_the_tries() -> None:
    tried = replace(EMPTY, **asdict(HEADSET))
    asked = OpenDevices("default", "default", lane="devices.retry")
    opened = devices_opened(State().put(tried), DevicesOpened(asked, "Mic", "Phones"))
    assert (opened.effects, opened.state[PlaybackState].error) == ((), None)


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
    assert (opened.effects, opened.state[PlaybackState].error) == ((), None)


def test_a_choice_of_the_default_that_opens_no_headphones_is_tried_again() -> None:
    choice = ChooseDevices(headphones="default")
    before_a_list = choice.apply(State().put(DevicesState("Mic", "")))
    asked = before_a_list.reply_on
    assert isinstance(asked, OpenDevices)
    listed = device_list_changed(before_a_list.state, HEADSET)
    without = devices_opened(listed.state, DevicesOpened(asked, "Mic", None))
    assert without.effects[2:] == (OpenDevices("Mic", "default"),)
    none = replace(without.state[DevicesState], chosen_headphones="")
    chose = choice.apply(State().put(none))
    assert chose.reply_on == asked
    without = devices_opened(chose.state, DevicesOpened(asked, "Mic", None))
    assert without.effects[2:] == (ENDED.of,)
