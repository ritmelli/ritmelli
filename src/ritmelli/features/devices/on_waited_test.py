from dataclasses import replace

import pytest

from ritmelli.features.devices.on_device_list_changed import device_list_changed
from ritmelli.features.devices.on_devices_not_opened import devices_not_opened
from ritmelli.features.devices.on_waited import waited
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Message, Outcome, State
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.ports.sound_device.effects import (
    DeviceListChanged,
    DevicesNotOpened,
    OpenDevices,
)
from ritmelli.ports.sound_device.tuning import WATCH_S

CHOSEN = State().put(DevicesState("Mic", ""))
ENDED = Waited(Wait(WATCH_S, lane="devices.again"), "2026-01-01T00:00:00+00:00")


def test_a_start_with_no_device_says_so_and_asks_for_the_chosen_ones_after_a_turn() -> (
    None
):
    said = Message(
        "devices.unopened",
        {"detail": "no microphone"},
        "Couldn't start the audio (no microphone). Make sure the microphone and headphones are connected. If the problem continues, close and reopen Ritmelli.",
    )
    shown = CHOSEN.put(PlaybackState(error=said))
    started = devices_not_opened(CHOSEN, DevicesNotOpened("no microphone"))
    assert started == Outcome(shown, effects=(ENDED.of,))
    assert waited(started.state, ENDED) == Outcome(
        shown.put(DevicesState("Mic", "", list_reopens=1)),
        effects=(OpenDevices("Mic", None, lane="devices.retry"),),
    )


def test_a_start_with_the_chosen_mic_missing_opens_the_default_on_the_first_list() -> (
    None
):
    listed = device_list_changed(CHOSEN, DeviceListChanged(("Usb",), (), "Usb", None))
    assert listed.effects == (OpenDevices("default", None),)


def test_a_wait_that_ends_with_a_device_open_opens_nothing() -> None:
    opened = State().put(DevicesState("Mic", "", active_mic="Usb"))
    assert waited(opened, ENDED) == Outcome(opened)


def test_a_list_with_no_device_counts_as_read_so_a_default_that_comes_opens() -> None:
    empty = device_list_changed(State(), DeviceListChanged((), (), None, None))
    came = DeviceListChanged(("Mic",), ("Phones",), "Mic", "Phones")
    opened = device_list_changed(empty.state, came)
    assert opened.effects == (OpenDevices("default", "default"),)


@pytest.mark.parametrize("lane", ["devices.again", "devices.reader"])
def test_a_wait_that_ends_with_a_choice_on_its_way_opens_nothing(lane: str) -> None:
    closed = DevicesState("Mic", "", reader_lost=True, list_read=True)
    choosing = State().put(replace(closed, choosing="devices.choose_mic"))
    ended = replace(ENDED, of=Wait(2.0, lane=lane))
    assert waited(choosing, ended) == Outcome(choosing)
