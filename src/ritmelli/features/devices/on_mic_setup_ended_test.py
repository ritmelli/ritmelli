from collections.abc import Callable
from dataclasses import replace

import pytest

from ritmelli.features.devices.on_devices_failed import devices_failed
from ritmelli.features.devices.on_devices_opened import devices_opened
from ritmelli.features.devices.on_mic_setup_ended import mic_setup_ended
from ritmelli.features.devices.on_waited import waited
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Outcome, Result, State
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.ports.sound_device.effects import (
    CheckDevices,
    DevicesFailed,
    DevicesOpened,
    MicSetupEnded,
    OpenDevices,
    RunMicSetup,
)

USB = "Mic (Usb)"
CHOSEN = State().put(DevicesState(USB, "Phones"))
BUDS = OpenDevices(USB, "Buds", lane="devices.choose_headphones")


def test_a_mic_setup_that_ended_opens_the_devices_then_checks_every_device() -> None:
    ended = MicSetupEnded(RunMicSetup(USB), None)
    reopen, every = OpenDevices(USB, "Phones"), CheckDevices(only_recorded=False)
    once = DevicesState(USB, "Phones", mic_setup_for=(USB,), silent_checked=True)
    checked = State().put(once)
    first = mic_setup_ended(CHOSEN, ended)
    again = mic_setup_ended(first.state, ended)
    assert (first, again) == (Outcome(checked, effects=(reopen, every)),) * 2


def test_a_mic_setup_that_failed_says_the_mic_is_not_ready_and_opens_nothing() -> None:
    ended = MicSetupEnded(RunMicSetup(USB), "the task ran past 92 s")
    another = State().put(DevicesState(mic_setup_for=("Headset",)))
    done = mic_setup_ended(another, ended)
    error = done.state[PlaybackState].error
    assert error is not None and done.effects == ()
    assert done.state[DevicesState].mic_setup_for == ("Headset", USB)
    assert (error.key, error.params) == ("devices.mic_not_ready", {"name": USB})


def _opened(state: State) -> Outcome[Result]:
    return devices_opened(state, DevicesOpened(BUDS, USB, "Buds"))


def _refused(state: State) -> Outcome[Result]:
    return devices_failed(state, DevicesFailed(BUDS, "no Buds"))


@pytest.mark.parametrize(
    ("answer", "headphones"), [(_opened, "Buds"), (_refused, "Phones")]
)
def test_a_mic_setup_that_ended_waits_for_a_choice_then_opens_the_devices_it_left(
    answer: Callable[[State], Outcome[Result]], headphones: str
) -> None:
    choosing = State().put(replace(CHOSEN[DevicesState], choosing=BUDS.lane))
    later = Wait(2.0, lane="devices.mic_setup")
    turn = Waited(later, "2026-01-01T00:00:00+00:00")
    ended = mic_setup_ended(choosing, MicSetupEnded(RunMicSetup(USB), None))
    answered = answer(ended.state)
    assert ended.effects == (later, CheckDevices(only_recorded=False))
    assert waited(ended.state, turn) == Outcome(ended.state, effects=(later,))
    assert waited(answered.state, turn).effects == (OpenDevices(USB, headphones),)
