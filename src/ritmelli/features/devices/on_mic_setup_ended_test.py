from dataclasses import replace

import pytest

from ritmelli.features.devices.on_device_list_changed import device_list_changed
from ritmelli.features.devices.on_devices_opened import devices_opened
from ritmelli.features.devices.on_mic_checked_test import NOT_READY
from ritmelli.features.devices.on_mic_setup_ended import mic_setup_ended
from ritmelli.features.devices.ops.answer_waiting import OPENING
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Message, Outcome, State
from ritmelli.ports.sound_device.effects import (
    CheckDevices,
    DeviceListChanged,
    DevicesOpened,
    MicSetupEnded,
    OpenDevices,
    RunMicSetup,
)

USB = "Mic (Usb)"
CHOSEN = State().put(DevicesState(USB, "Phones"))
DESK_RUNS = Message("devices.mic_setup_running", {"name": "Desk"}, "Preparing")


def test_a_mic_setup_that_ended_opens_the_devices_then_checks_every_device() -> None:
    ended = MicSetupEnded(RunMicSetup(USB), None)
    reopen, every = OpenDevices(USB, "Phones"), CheckDevices(only_recorded=False)
    once = DevicesState(USB, "Phones", mic_setup_for=(USB,), silent_checked=True)
    checked = State().put(replace(once, mics_waiting=(OPENING,)))
    first = mic_setup_ended(CHOSEN, ended)
    again = mic_setup_ended(State().put(once), ended)
    assert (first, again) == (Outcome(checked, effects=(reopen, every)),) * 2


def test_a_mic_setup_that_failed_says_the_mic_is_not_ready_and_opens_nothing() -> None:
    ended = MicSetupEnded(RunMicSetup(USB), "the task ran past 92 s")
    another = State().put(DevicesState(mic_setup_for=("Headset",)))
    done = mic_setup_ended(another, ended)
    error = done.state[PlaybackState].error
    assert error is not None and done.effects == ()
    assert done.state[DevicesState].mic_setup_for == ("Headset", USB)
    assert (error.key, error.params) == ("devices.mic_not_ready", {"name": USB})


def test_a_mic_setup_that_ended_as_a_choice_opens_is_read_by_its_answer() -> None:
    choice = OpenDevices("usb", None, lane="devices.choose")
    choosing = replace(CHOSEN[DevicesState], choosing=choice.lane, list_reopens=1)
    done, every = MicSetupEnded(RunMicSetup(USB), None), CheckDevices(False)
    ended = mic_setup_ended(State().put(choosing), done)
    checked = replace(choosing, mic_setup_for=(USB,), silent_checked=True)
    assert ended == Outcome(
        State().put(replace(checked, list_reopens=-1)), effects=(every,)
    )
    listed = device_list_changed(
        ended.state, DeviceListChanged((USB,), ("Phones",), USB, "Phones")
    )
    left = device_list_changed(
        ended.state, DeviceListChanged(("Mic",), ("Phones",), "Mic", "Phones")
    )
    states = (ended.state, "usb"), (listed.state, USB), (left.state, "default")
    for each, asked in states:
        answered = devices_opened(each, DevicesOpened(choice, USB, None))
        assert answered.effects[2:] == (OpenDevices(asked, None),)


@pytest.mark.parametrize(
    ("prepared", "before", "after"),
    [
        (("Desk",), DESK_RUNS, None),
        (("Headset",), DESK_RUNS, DESK_RUNS),
        ((), NOT_READY, NOT_READY),
    ],
)
def test_a_failure_that_waits_takes_away_only_the_text_of_a_setup_that_ended(
    prepared: tuple[str, ...], before: Message, after: Message | None
) -> None:
    empty = DevicesState(list_read=True, mic_setup_for=prepared)
    failed = MicSetupEnded(RunMicSetup(USB), "the task ran past 92 s")
    waits = replace(empty, mic_setup_for=(*prepared, USB), mics_waiting=(USB,))
    shown = State().put(PlaybackState(error=before)).put(empty)
    left = State().put(PlaybackState(error=after)).put(waits)
    assert mic_setup_ended(shown, failed) == Outcome(left)
