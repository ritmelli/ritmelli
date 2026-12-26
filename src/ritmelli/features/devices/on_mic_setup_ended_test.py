import pytest

from ritmelli.features.devices.on_mic_checked import mic_checked
from ritmelli.features.devices.on_mic_checked_test import PLAY_FAILED
from ritmelli.features.devices.on_mic_setup_ended import mic_setup_ended
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Message, Outcome, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.ports.sound_device.effects import (
    CheckDevices,
    MicChecked,
    MicSetupEnded,
    OpenDevices,
    RunMicSetup,
)

USB = "Mic (Usb)"
LOOK = Wait(2.0, lane="devices.again")
CHOSEN = State().put(DevicesState(USB, "Phones"))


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


@pytest.mark.parametrize(
    ("inputs", "outputs", "other"),
    [
        ((), ("Speakers",), None),
        (("Headset",), ("Speakers",), PLAY_FAILED),
        (("Headset",), (), None),
    ],
)
def test_a_mic_that_left_while_it_opened_or_was_prepared_is_said_nothing_of(
    inputs: tuple[str, ...], outputs: tuple[str, ...], other: Message | None
) -> None:
    without, late = DevicesState(inputs=inputs, outputs=outputs), MicChecked(USB, False)
    preparing = mic_checked(State(), late).state.put(without)
    shown = preparing if other is None else errored(preparing, other)
    for left in (State().put(without), shown):
        assert mic_checked(left, late) == Outcome(left, effects=(LOOK,))
    failed = MicSetupEnded(RunMicSetup(USB), "the task ran past 92 s")
    ended = mic_setup_ended(shown, failed)
    assert ended.state[DevicesState].mic_setup_for == (USB,)
    ready = mic_setup_ended(shown, MicSetupEnded(RunMicSetup(USB), None))
    every = CheckDevices(only_recorded=False)
    assert ready.effects == (OpenDevices("default", "default"), every)
    checked = mic_checked(ready.state, late)
    assert (ended.effects, checked.effects) == ((), (LOOK,))
    for done in (ended, checked):
        assert done.state[PlaybackState].error == other


def test_a_mic_that_the_list_may_still_have_is_prepared() -> None:
    lists = (
        DevicesState(inputs=("Headset", USB)),
        DevicesState(inputs=("Headset",), default_input=USB),
        DevicesState(inputs=("",)),
    )
    checks = [mic_checked(State().put(each), MicChecked(USB, False)) for each in lists]
    assert [each.effects for each in checks] == [(RunMicSetup(USB),)] * 3
