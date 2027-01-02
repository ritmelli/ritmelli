from dataclasses import replace

import pytest

from ritmelli.features.devices import on_device_list_waiting_test as waiting
from ritmelli.features.devices.on_devices_opened import devices_opened
from ritmelli.features.devices.on_mic_checked import mic_checked
from ritmelli.features.devices.on_mic_setup_ended import mic_setup_ended
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Message, Outcome, State
from ritmelli.ports.sound_device.effects import (
    CheckDevices,
    MicChecked,
    MicSetupEnded,
    RunMicSetup,
)

USB = "Mic (Usb)"
HEADSET = "Headset (Bluetooth)"
NOT_READY = Message("devices.mic_not_ready", {"name": USB}, "Couldn't prepare")
PLAY_FAILED = Message("queue.play_failed", {"title": "One"}, "Couldn't play")
CHECKED = DevicesState(silent_checked=True)


@pytest.mark.parametrize(
    ("before", "after"), [(None, None), (NOT_READY, None), (PLAY_FAILED, PLAY_FAILED)]
)
def test_a_mic_with_the_filter_asks_nothing_and_takes_away_only_a_mic_warning(
    before: Message | None, after: Message | None
) -> None:
    shown = State().put(PlaybackState(error=before)).put(CHECKED)
    left = State().put(PlaybackState(error=after)).put(CHECKED)
    assert mic_checked(shown, MicChecked(USB, True)) == Outcome(left)


def test_the_first_mic_found_ready_checks_the_recorded_silent_devices_once() -> None:
    first = mic_checked(State(), MicChecked(USB, True))
    again = mic_checked(first.state, MicChecked(HEADSET, True))
    recorded = CheckDevices(only_recorded=True)
    assert (first.effects, again) == ((recorded,), Outcome(first.state))


def test_a_mic_checked_in_the_middle_of_its_setup_is_not_said_to_have_failed() -> None:
    unfiltered = MicChecked(USB, False)
    first = mic_checked(State(), unfiltered)
    middle = mic_checked(first.state, unfiltered)
    ended = mic_setup_ended(middle.state, MicSetupEnded(RunMicSetup(USB), None))
    reopened = waiting.sound.DevicesOpened(waiting.DEFAULTS, USB, "Phones")
    ended = waiting.devices_opened(ended.state, reopened)
    after = mic_checked(ended.state, unfiltered)
    error = after.state[PlaybackState].error
    assert middle == Outcome(first.state)
    assert error is not None and after.effects == ()
    assert (error.key, error.params) == ("devices.mic_not_ready", {"name": USB})


def test_a_setup_stays_pending_when_another_mic_takes_its_place() -> None:
    state, seen = State(), list[tuple[object, ...]]()
    for mic in (USB, HEADSET, USB):
        done = mic_checked(state, MicChecked(mic, False))
        state, error = done.state, done.state[PlaybackState].error
        assert error is not None
        seen.append((done.effects, error.key, error.params))
    assert seen == [
        ((RunMicSetup(USB),), "devices.mic_setup_running", {"name": USB}),
        ((RunMicSetup(HEADSET),), "devices.mic_setup_running", {"name": HEADSET}),
        ((), "devices.mic_setup_running", {"name": HEADSET}),
    ]
    ended = mic_setup_ended(state, MicSetupEnded(RunMicSetup(USB), "busy"))
    assert mic_checked(ended.state, MicChecked(HEADSET, False)) == Outcome(ended.state)
    again = mic_checked(ended.state, MicChecked(USB.upper(), False))
    assert not again.effects
    assert waiting.said(again.state) == ("devices.mic_not_ready", {"name": USB.upper()})
    opened = waiting.sound.DevicesOpened(waiting.DEFAULTS, USB, None)

    def in_use(before: State, mic: str) -> State:
        open_now = devices_opened(before, replace(opened, mic=mic)).state
        return mic_checked(open_now, MicChecked(mic, False)).state

    def failed(before: State, mic: str) -> tuple[str, object] | None:
        ended = mic_setup_ended(before, MicSetupEnded(RunMicSetup(mic), "busy"))
        return waiting.said(ended.state)

    headset_running = ("devices.mic_setup_running", {"name": HEADSET})
    usb_not_ready = ("devices.mic_not_ready", {"name": USB})
    assert failed(in_use(state, HEADSET), USB) == headset_running
    assert failed(in_use(ended.state, USB), HEADSET) == usb_not_ready
    assert failed(in_use(state, USB), "Desk") == (usb_not_ready[0], {"name": "Desk"})
    told = in_use(ended.state, USB)
    song = told.put(PlaybackState(error=PLAY_FAILED))
    assert failed(song, HEADSET) == (usb_not_ready[0], {"name": HEADSET})
    both = replace(told[DevicesState], mic_setup_for=(USB, HEADSET))
    crossed = told.put(replace(both, mics_waiting=(HEADSET, "Desk")))
    back = mic_checked(crossed, MicChecked(USB, False))
    assert back.effects == (RunMicSetup("Desk"),)
    assert waiting.said(back.state) == usb_not_ready
    first = replace(both, mic_setup_for=(HEADSET,), mics_waiting=(USB, HEADSET))
    usb_running = ("devices.mic_setup_running", {"name": USB})
    assert failed(State().put(first), "Desk") == usb_running
