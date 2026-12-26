from dataclasses import replace

from ritmelli.features.devices.on_devices_opened import devices_opened
from ritmelli.features.devices.on_mic_setup_ended import mic_setup_ended
from ritmelli.features.devices.on_waited import waited
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.ports.sound_device.effects import (
    CheckDevices,
    DevicesOpened,
    MicSetupEnded,
    OpenDevices,
    RunMicSetup,
)
from ritmelli.ports.sound_device.tuning import WATCH_S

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


def test_a_mic_setup_that_ended_waits_for_a_choice_then_opens_the_devices() -> None:
    listed = DevicesState(USB, "Phones", "Mic", inputs=(USB,), outputs=("Phones",))
    choosing = replace(listed, choosing="devices.choose_mic", list_read=True)
    checked = replace(choosing, mic_setup_for=(USB,), silent_checked=True)
    later = Wait(WATCH_S, lane="devices.mic_setup")
    turn = Waited(later, "2026-01-01T00:00:00+00:00")
    done, every = MicSetupEnded(RunMicSetup(USB), None), CheckDevices(False)
    ended = mic_setup_ended(State().put(choosing), done)
    assert ended == Outcome(State().put(checked), effects=(later, every))
    assert waited(ended.state, turn) == Outcome(ended.state, effects=(later,))
    choice = OpenDevices("usb", "Phones", lane=choosing.choosing)
    opened = devices_opened(ended.state, DevicesOpened(choice, USB, "Phones"))
    assert waited(opened.state, turn).effects == (OpenDevices(USB, "Phones"),)
