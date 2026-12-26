from dataclasses import replace

from ritmelli.features.devices.on_device_list_changed import device_list_changed
from ritmelli.features.devices.on_mic_checked import mic_checked
from ritmelli.features.devices.on_mic_setup_ended import mic_setup_ended
from ritmelli.features.devices.on_mic_setup_ended_test import LOOK
from ritmelli.features.devices.on_waited import waited
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.ports.sound_device.effects import (
    DeviceListChanged,
    MicChecked,
    MicSetupEnded,
    OpenDevices,
    RunMicSetup,
)

LATE = MicChecked("Usb", False)
ENDED = Waited(LOOK, "2026-01-01T00:00:00+00:00")
BOTH = DeviceListChanged(("Desk", "Usb"), ("Phones",), "Desk", "Phones")
IN_USE = DevicesState(
    active_mic="Usb",
    inputs=("Desk",),
    outputs=("Phones",),
    default_input="Desk",
    default_output="Phones",
    list_read=True,
)


def test_a_mic_in_use_that_the_list_did_not_have_opens_again_when_it_comes() -> None:
    dropped = mic_checked(State().put(IN_USE), LATE)
    came = device_list_changed(dropped.state, BOTH)
    later = device_list_changed(came.state, replace(BOTH, outputs=("Phones", "Buds")))
    other = device_list_changed(
        dropped.state, replace(BOTH, inputs=("Desk", "Headset"))
    )
    assert dropped.effects == (LOOK,)
    assert came.effects == (OpenDevices("default", "default"),)
    assert (later.effects, other.effects) == ((), ())


def test_the_text_of_a_setup_goes_once_it_is_over_when_the_next_mic_left_too() -> None:
    preparing = mic_checked(State(), MicChecked("Desk", False)).state
    neither = preparing.put(DevicesState(outputs=("Phones",)))
    over = mic_setup_ended(neither, MicSetupEnded(RunMicSetup("Desk"), None)).state
    during = mic_checked(neither, LATE).state[PlaybackState].error
    assert during is not None and during.params == {"name": "Desk"}
    assert mic_checked(over, LATE).state[PlaybackState].error is None


def test_a_chosen_mic_that_left_while_it_opened_gives_way_to_the_default() -> None:
    chosen = replace(IN_USE, chosen_mic="Usb")
    dropped = mic_checked(State().put(chosen), LATE)
    assert dropped.effects == (ENDED.of,)
    assert waited(dropped.state, ENDED) == Outcome(
        State().put(replace(chosen, list_reopens=1)),
        effects=(OpenDevices("default", "default", lane="devices.retry"),),
    )


def test_a_mic_that_left_stays_past_the_tries_or_with_no_other_to_open() -> None:
    tried = State().put(replace(IN_USE, list_reopens=3))
    cable = State().put(replace(IN_USE, inputs=("CABLE",), default_input="CABLE"))
    back = State().put(replace(IN_USE, inputs=BOTH.inputs))
    of_another = Waited(Wait(2.0, lane="queue.again"), ENDED.at)
    assert mic_checked(tried, LATE) == Outcome(tried)
    for state, event in (
        (cable, ENDED),
        (back, ENDED),
        (State().put(IN_USE), of_another),
    ):
        assert waited(state, event) == Outcome(state)
