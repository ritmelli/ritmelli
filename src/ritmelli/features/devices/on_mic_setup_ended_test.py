import pytest

from ritmelli.features.devices.on_mic_checked import mic_checked
from ritmelli.features.devices.on_mic_checked_test import PLAY_FAILED
from ritmelli.features.devices.on_mic_setup_ended import mic_setup_ended
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Message, Outcome, State
from ritmelli.ports.sound_device.effects import (
    CheckDevices,
    MicChecked,
    MicSetupEnded,
    OpenDevices,
    RunMicSetup,
)

USB = "Mic (Usb)"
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
    devices = DevicesState(inputs=("Headset",), mic_setup_for=("Headset",))
    another = State().put(devices)
    done = mic_setup_ended(another, ended)
    error = done.state[PlaybackState].error
    assert error is not None and done.effects == ()
    assert done.state[DevicesState].mic_setup_for == ("Headset", USB)
    assert (error.key, error.params) == ("devices.mic_not_ready", {"name": USB})


@pytest.mark.parametrize(
    ("inputs", "outputs", "other"),
    [((), ("Speakers",), None), (("CABLE",), (), PLAY_FAILED)],
)
def test_the_last_mic_that_left_while_it_opened_or_was_prepared_is_said_nothing_of(
    inputs: tuple[str, ...], outputs: tuple[str, ...], other: Message | None
) -> None:
    without = DevicesState(USB, inputs=inputs, outputs=outputs)
    late = MicChecked(USB, False)
    preparing = mic_checked(State(), late).state.put(without)
    shown = preparing if other is None else errored(preparing, other)
    for left in (State().put(without), shown):
        assert mic_checked(left, late) == Outcome(left)
    failed = MicSetupEnded(RunMicSetup(USB), "the task ran past 92 s")
    ended = mic_setup_ended(shown, failed)
    ready = mic_setup_ended(shown, MicSetupEnded(RunMicSetup(USB), None))
    every = CheckDevices(only_recorded=False)
    assert ready.effects == (OpenDevices("default", "default"), every)
    next_left = MicChecked("Headset", False)
    checks = mic_checked(ready.state, late), mic_checked(ready.state, next_left)
    for done in (ended, *checks):
        assert (done.effects, done.state[PlaybackState].error) == ((), other)


def test_a_mic_is_prepared_when_the_list_may_have_it_or_another_can_open() -> None:
    speakers = ("Speakers",)
    lists = (
        (USB, DevicesState()),
        (USB, DevicesState(inputs=("",))),
        (USB, DevicesState(outputs=speakers, default_input="")),
        (USB, DevicesState(inputs=("Headset",))),
        (USB, DevicesState("CABLE", inputs=("CABLE",))),
        ("CABLE", DevicesState(inputs=("CABLE",))),
    )
    for mic, listed in lists:
        checked = mic_checked(State().put(listed), MicChecked(mic, False))
        assert checked.effects == (RunMicSetup(mic),)
