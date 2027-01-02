from dataclasses import asdict, replace

import pytest

from ritmelli.features.devices.choose_devices import ChooseDevices
from ritmelli.features.devices.on_device_list_changed import device_list_changed
from ritmelli.features.devices.on_device_list_choice_test import DEFAULTS as ASKED
from ritmelli.features.devices.on_device_list_renamed_test import ONLY_MIC as HEADSET
from ritmelli.features.devices.on_devices_opened import devices_opened
from ritmelli.features.devices.on_devices_opened_no_mic_test import RETRY
from ritmelli.features.devices.on_waited import waited
from ritmelli.features.devices.on_waited_test import ENDED
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.devices.tuning import LIST_TRIES
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.sound_device.effects import (
    DeviceListChanged,
    DevicesOpened,
    OpenDevices,
)
from ritmelli.storage.effects import SaveSettings

EMPTY = DevicesState(list_read=True)
MOVED = replace(HEADSET, outputs=("Phones", "Buds"), default_output="Buds")
CABLE = replace(HEADSET, outputs=("Cable In",), default_output="Cable In")
UNLISTED = replace(HEADSET, outputs=("Buds",))


def test_default_headphones_the_open_did_not_find_are_tried_again_up_to_the_limit() -> (
    None
):
    came = device_list_changed(State().put(EMPTY), HEADSET)
    assert came.effects == (ASKED,)
    state, asked, waits = came.state, ASKED, list[object]()
    for _ in range(int(LIST_TRIES)):
        without = devices_opened(state, DevicesOpened(asked, "Mic", None))
        waits.append(without.effects)
        again = waited(without.state, ENDED)
        assert again.effects == (RETRY,)
        state, asked = again.state, RETRY
    assert waits == [*[(ENDED.of,)] * (int(LIST_TRIES) - 1), ()]
    found = devices_opened(came.state, DevicesOpened(ASKED, "Mic", "Phones"))
    assert found.effects == waited(found.state, ENDED).effects == ()
    moved = device_list_changed(
        devices_opened(came.state, DevicesOpened(ASKED, "Mic", None)).state, MOVED
    )
    assert (moved.effects, waited(moved.state, ENDED).effects) == ((ASKED,), ())


def test_default_headphones_named_before_they_are_listed_open_once_they_are() -> None:
    named = device_list_changed(State().put(EMPTY), UNLISTED)
    alone = devices_opened(named.state, DevicesOpened(ASKED, "Mic", None))
    assert (alone.effects, waited(alone.state, ENDED).effects) == ((), ())
    assert device_list_changed(alone.state, HEADSET).effects == (ASKED,)


@pytest.mark.parametrize(("headphones", "listed"), [("", HEADSET), ("default", CABLE)])
def test_an_open_with_no_default_headphones_to_find_is_not_tried_again(
    headphones: str, listed: DeviceListChanged
) -> None:
    devices = replace(EMPTY, chosen_headphones=headphones, **asdict(listed))
    asked = OpenDevices("default", headphones or None)
    opened = devices_opened(State().put(devices), DevicesOpened(asked, "Mic", None))
    assert opened.effects == ()
    assert "unopened_headphones" not in str(opened.state[PlaybackState].error)


def test_a_choice_of_the_default_that_finds_no_headphones_is_tried_again() -> None:
    none = replace(EMPTY, chosen_headphones="", active_mic="Mic", **asdict(HEADSET))
    chose = ChooseDevices(headphones="default").apply(State().put(none))
    assert isinstance(chose.reply_on, OpenDevices)
    without = devices_opened(chose.state, DevicesOpened(chose.reply_on, "Mic", None))
    assert without.effects[2:] == (ENDED.of,)
    devices = replace(without.state[DevicesState], reader_lost=True, reader_reopens=1)
    lost = State().put(devices)
    by_retry = devices_opened(lost, DevicesOpened(RETRY, "Mic", None))
    assert by_retry == Outcome(lost, (ENDED.of,))


def test_a_mic_chosen_with_the_headphones_unopened_opens_alone_and_they_are_tried() -> (
    None
):
    alone = replace(EMPTY, active_mic="Mic", **asdict(HEADSET))
    asked = OpenDevices("Mic", None, lane="devices.choose_mic")
    for headphones in "default", "Unplugged":
        before = State().put(replace(alone, chosen_headphones=headphones))
        chose = ChooseDevices("Mic").apply(before)
        assert chose.reply_on == asked
        opened = devices_opened(chose.state, DevicesOpened(asked, "Mic", None))
        saved = SaveSettings("devices.chosen_headphones", headphones)
        assert opened.effects[1:] == (saved, replace(ASKED, mic="Mic"))
        assert opened.state[DevicesState].list_reopens == 0
    cable = replace(alone, chosen_mic="Cable Out", inputs=("Cable Out",))
    both = ChooseDevices("default").apply(State().put(cable))
    assert both.reply_on == replace(ASKED, lane="devices.choose_mic")
