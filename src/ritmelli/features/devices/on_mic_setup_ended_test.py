from ritmelli.features.devices.on_mic_setup_ended import mic_setup_ended
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.sound_device.effects import (
    CheckDevices,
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
    another = State().put(DevicesState(mic_setup_for=("Headset",)))
    done = mic_setup_ended(another, ended)
    error = done.state[PlaybackState].error
    assert error is not None and done.effects == ()
    assert done.state[DevicesState].mic_setup_for == ("Headset", USB)
    assert (error.key, error.params) == ("devices.mic_not_ready", {"name": USB})
