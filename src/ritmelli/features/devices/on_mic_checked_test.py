from dataclasses import replace

import pytest

from ritmelli.features.devices import on_device_list_waiting_test as waiting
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
    opened = waiting.devices_opened(ended.state, replace(waiting.REOPENED, mic=USB))
    after = mic_checked(opened.state, unfiltered)
    error = after.state[PlaybackState].error
    assert middle == Outcome(first.state)
    assert error is not None and after.effects == ()
    assert (error.key, error.params) == ("devices.mic_not_ready", {"name": USB})


def test_a_setup_stays_pending_when_another_mic_takes_its_place() -> None:
    state, seen = State(), list[tuple[tuple[object, ...], str, object]]()
    for mic in (USB, HEADSET, USB.upper()):
        done = mic_checked(state, MicChecked(mic, False))
        state, error = done.state, done.state[PlaybackState].error
        assert error is not None
        seen.append((done.effects, error.key, error.params))
    assert seen == [
        ((RunMicSetup(USB),), "devices.mic_setup_running", {"name": USB}),
        ((RunMicSetup(HEADSET),), "devices.mic_setup_running", {"name": HEADSET}),
        ((), "devices.mic_setup_running", {"name": HEADSET}),
    ]
    (setup,) = seen[0][0]
    assert isinstance(setup, RunMicSetup)
    ended = mic_setup_ended(state, MicSetupEnded(setup, "busy"))
    assert mic_checked(ended.state, MicChecked(HEADSET, False)) == Outcome(ended.state)
    again = mic_checked(ended.state, MicChecked(USB.upper(), False))
    warning = again.state[PlaybackState].error
    assert again.effects == () and warning is not None
    assert warning.key == "devices.mic_not_ready"
    assert warning.params == {"name": USB.upper()}
