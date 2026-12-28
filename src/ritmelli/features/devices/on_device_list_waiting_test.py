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
from ritmelli.kernel import Outcome, State
from ritmelli.ports.sound_device import effects as sound

NO_INPUT = DevicesState(active_mic="Usb", list_read=True, **asdict(NO_MIC))
ONLY_THE_DEFAULT = replace(NO_MIC, default_input="Usb")
BACK = replace(ONLY_THE_DEFAULT, inputs=("Usb",))
NOT_READY = ("devices.mic_not_ready", {"name": "Usb"})
UNFILTERED = sound.MicChecked("Usb", False)
FILTERED = sound.MicChecked("Usb", True)
FAILED = sound.MicSetupEnded(sound.RunMicSetup("Usb"), "the task ran past 92 s")
SUCCEEDED = replace(FAILED, error=None)
LISTED = State().put(replace(NO_INPUT, inputs=BACK.inputs))
BUDS = sound.DevicesOpened(HEADPHONES, "Usb", "Buds")
REOPENED = sound.DevicesOpened(DEFAULTS, "Usb", "Phones")


def said(state: State) -> tuple[str, object] | None:
    error = state[PlaybackState].error
    return None if error is None else (error.key, error.params)


def test_a_mic_needs_setup_on_return() -> None:
    waits = mic_checked(State().put(NO_INPUT), UNFILTERED)
    first = device_list_changed(waits.state, ONLY_THE_DEFAULT)
    back = device_list_changed(first.state, BACK)
    assert (waits.effects, first.effects, said(first.state)) == ((), (), None)
    assert back.effects == (FAILED.of,)
    assert said(back.state) == ("devices.mic_setup_running", {"name": "Usb"})
    assert not back.state[DevicesState].mics_waiting


def test_a_timeout_waits_unless_a_newer_check_found_the_filter() -> None:
    left = device_list_changed(mic_checked(LISTED, UNFILTERED).state, ONLY_THE_DEFAULT)
    waits = mic_setup_ended(left.state, FAILED)
    back = device_list_changed(waits.state, BACK)
    assert said(left.state) == ("devices.mic_setup_running", {"name": "Usb"})
    assert (said(waits.state), said(back.state)) == (None, NOT_READY)
    ready = mic_checked(devices_opened(left.state, BUDS).state, FILTERED)
    late = mic_setup_ended(ready.state, FAILED).state
    assert late[DevicesState].mic_setup_for == ("Usb",)
    assert not late[DevicesState].mics_waiting and said(late) is None
    lost = mic_checked(ready.state, UNFILTERED)
    assert not lost.effects and not lost.state[DevicesState].mics_waiting
    failed = mic_setup_ended(lost.state, FAILED)
    assert failed.state[DevicesState].mics_waiting == ("Usb",)


def test_only_a_mic_checked_after_its_setup_is_said_not_ready_once_it_is_back() -> None:
    listed = State().put(replace(NO_INPUT, inputs=("Usb",), mic_setup_for=("Desk",)))
    loading, _ = load(mic_checked(listed, UNFILTERED).state, ONE, 0.0, False)
    left = device_list_changed(loading, ONLY_THE_DEFAULT)
    assert mic_checked(left.state, UNFILTERED) == Outcome(left.state)
    ended = mic_setup_ended(left.state, SUCCEEDED)
    opened = devices_opened(ended.state, REOPENED)
    waits = mic_checked(opened.state, UNFILTERED)
    assert said(waits.state) is None
    assert said(device_list_changed(waits.state, BACK).state) == NOT_READY
    ready = mic_checked(waits.state, FILTERED)
    back = device_list_changed(ready.state, BACK)
    assert (back.effects, said(back.state)) == ((), None)


def test_a_mic_that_waited_is_prepared_also_with_a_choice_on_its_way() -> None:
    chosen = replace(NO_INPUT, chosen_mic="Desk", choosing="devices.choose_mic")
    both = replace(BACK, inputs=("Desk", "Usb"))
    cancelled = State().put(replace(chosen, active_mic="Desk", inputs=both.inputs))
    assert mic_checked(cancelled, UNFILTERED) == Outcome(cancelled)
    waits = mic_checked(State().put(chosen), UNFILTERED)
    assert device_list_changed(waits.state, both).effects == (FAILED.of,)


def test_each_mic_that_waited_is_answered() -> None:
    away = device_list_changed(State(), ONLY_THE_DEFAULT)
    desk = mic_checked(away.state, sound.MicChecked("Desk", False))
    usb = mic_checked(desk.state, UNFILTERED)
    again = mic_checked(usb.state, sound.MicChecked("USB", False))
    ready = mic_checked(again.state, FILTERED)
    assert ready.state[DevicesState].mics_waiting == ("Desk",)
    failed = mic_setup_ended(ready.state, FAILED)
    back = device_list_changed(failed.state, BACK)
    assert (back.effects, said(back.state)) == ((sound.RunMicSetup("Desk"),), NOT_READY)
    choosing = replace(again.state[DevicesState], choosing=HEADPHONES.lane)
    prepared = mic_setup_ended(again.state.put(choosing), SUCCEEDED)
    assert prepared.state[DevicesState].mics_waiting == ("Desk",)


def test_loading_a_track_and_changing_headphones_cannot_start_a_second_setup() -> None:
    first = mic_checked(LISTED, UNFILTERED)
    loading, _ = load(first.state, ONE, 0.0, False)
    opened = devices_opened(loading, BUDS)
    second = mic_checked(opened.state, UNFILTERED)
    left = device_list_changed(second.state, NO_MIC)
    failed = mic_setup_ended(left.state, FAILED).state
    assert first.effects == (FAILED.of,) and second == Outcome(opened.state)
    assert failed[DevicesState].mics_waiting == ("Usb",) and said(failed) is None
