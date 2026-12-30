from dataclasses import asdict, replace

from ritmelli.features.devices.on_device_list_changed import device_list_changed
from ritmelli.features.devices.on_device_list_changed_test import NO_MIC
from ritmelli.features.devices.on_device_list_choice_test import DEFAULTS, HEADPHONES
from ritmelli.features.devices.on_devices_opened import devices_opened
from ritmelli.features.devices.on_mic_checked import mic_checked
from ritmelli.features.devices.on_mic_setup_ended import mic_setup_ended
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.ops.load import load
from ritmelli.features.playback.ops.started_test import ONE
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.voice.state import VoiceState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.sound_device import effects as sound

NO_INPUT = DevicesState(active_mic="Usb", list_read=True, **asdict(NO_MIC))
ONLY_THE_DEFAULT = replace(NO_MIC, default_input="Usb")
BACK = replace(ONLY_THE_DEFAULT, inputs=("Usb",))
NOT_READY = ("devices.mic_not_ready", {"name": "Usb"})
UNFILTERED = sound.MicChecked("Usb", False)
FILTERED = sound.MicChecked("Usb", True)
FAILED = sound.MicSetupEnded(sound.RunMicSetup("Usb"), "the task ran past 92 s")
LISTED = State().put(VoiceState(muted=True)).put(replace(NO_INPUT, inputs=BACK.inputs))
PREPARING = mic_checked(LISTED, sound.MicChecked("Desk", False)).state
SETTING_UP = mic_checked(LISTED, UNFILTERED)
REOPENED = sound.DevicesOpened(DEFAULTS, "Usb", "Phones")


def said(state: State) -> tuple[str, object] | None:
    error = state[PlaybackState].error
    return None if error is None else (error.key, error.params)


def test_each_mic_that_waited_is_answered() -> None:
    left = device_list_changed(SETTING_UP.state, ONLY_THE_DEFAULT).state
    waits = mic_checked(left, sound.MicChecked("Desk", False))
    assert not waits.effects and said(waits.state) == said(SETTING_UP.state)
    failed = mic_setup_ended(waits.state, FAILED)
    assert not failed.effects and said(failed.state) is None
    other = PREPARING[PlaybackState]
    assert mic_setup_ended(waits.state.put(other), FAILED).state[PlaybackState] == other
    back = device_list_changed(failed.state, BACK)
    setup = (sound.RunMicSetup("Desk"),)
    assert (back.effects, said(back.state)) == (setup, NOT_READY)
    ended = mic_setup_ended(waits.state, replace(FAILED, error=None))
    ready = mic_checked(devices_opened(ended.state, REOPENED).state, FILTERED)
    assert device_list_changed(ready.state, BACK).effects == setup


def test_only_a_mic_checked_after_its_setup_is_said_not_ready_once_it_is_back() -> None:
    loading, _ = load(SETTING_UP.state, ONE, 0.0, False)
    buds = sound.DevicesOpened(HEADPHONES, "Usb", "Buds")
    changed = devices_opened(loading, buds).state
    assert mic_checked(changed, sound.MicChecked("USB", False)) == Outcome(changed)
    left = device_list_changed(changed, ONLY_THE_DEFAULT).state
    ready = mic_checked(left, FILTERED).state
    late = mic_setup_ended(ready, FAILED).state[DevicesState]
    assert late.mic_setup_for == ("Usb",) and not late.mics_waiting
    lost = mic_checked(ready, UNFILTERED)
    assert not lost.effects and not lost.state[DevicesState].mics_waiting
    failed = mic_setup_ended(lost.state, FAILED).state
    assert failed[DevicesState].mics_waiting == ("Usb",) and said(failed) is None
    assert said(device_list_changed(failed, BACK).state) == NOT_READY
    cleared = mic_checked(failed, sound.MicChecked("USB", True))
    back = device_list_changed(cleared.state, BACK)
    assert (back.effects, said(back.state)) == ((), None)


def test_a_mic_that_waited_is_prepared_also_with_a_choice_on_its_way() -> None:
    chosen = replace(NO_INPUT, chosen_mic="Desk", choosing="devices.choose_mic")
    both = replace(BACK, inputs=("Desk", "Usb"))
    for active in None, "Desk":
        cancelled = State().put(replace(chosen, active_mic=active, inputs=both.inputs))
        assert mic_checked(cancelled, UNFILTERED) == Outcome(cancelled)
    for devices in NO_INPUT, chosen:
        waits = mic_checked(State().put(devices), UNFILTERED)
        first = device_list_changed(waits.state, ONLY_THE_DEFAULT)
        back = device_list_changed(first.state, both)
        assert (waits.effects, first.effects, said(first.state)) == ((), (), None)
        assert back.effects == (FAILED.of,)
        assert back.state[DevicesState].list_reopens == (-1 if devices.choosing else 0)
        assert said(back.state) == ("devices.mic_setup_running", {"name": "Usb"})
