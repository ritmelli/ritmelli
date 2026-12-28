from dataclasses import asdict, replace

from ritmelli.features.devices.choose_devices import ChooseDevices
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
SETTING_UP = mic_checked(LISTED, UNFILTERED)
BUDS = sound.DevicesOpened(HEADPHONES, "Usb", "Buds")
REOPENED = sound.DevicesOpened(DEFAULTS, "Usb", "Phones")


def said(state: State) -> tuple[str, object] | None:
    error = state[PlaybackState].error
    return None if error is None else (error.key, error.params)


def test_a_timeout_waits_unless_a_newer_check_found_the_filter() -> None:
    left = device_list_changed(SETTING_UP.state, ONLY_THE_DEFAULT)
    ready = mic_checked(devices_opened(left.state, BUDS).state, FILTERED)
    late = mic_setup_ended(ready.state, FAILED).state
    assert late[DevicesState].mic_setup_for == ("Usb",)
    assert not late[DevicesState].mics_waiting and said(late) is None
    lost = mic_checked(ready.state, UNFILTERED)
    assert not lost.effects and not lost.state[DevicesState].mics_waiting
    failed = mic_setup_ended(lost.state, FAILED)
    assert failed.state[DevicesState].mics_waiting == ("Usb",)


def test_only_a_mic_checked_after_its_setup_is_said_not_ready_once_it_is_back() -> None:
    loading, _ = load(SETTING_UP.state, ONE, 0.0, False)
    changed = devices_opened(loading, BUDS).state
    assert mic_checked(changed, UNFILTERED) == Outcome(changed)
    left = device_list_changed(changed, ONLY_THE_DEFAULT)
    assert mic_checked(left.state, UNFILTERED) == Outcome(left.state)
    failed = mic_setup_ended(left.state, FAILED).state
    assert failed[DevicesState].mics_waiting == ("Usb",) and said(failed) is None
    ended = mic_setup_ended(left.state, SUCCEEDED)
    opened = devices_opened(ended.state, replace(REOPENED, headphones="Buds"))
    waits = mic_checked(opened.state, UNFILTERED)
    back = device_list_changed(waits.state, BACK)
    assert (said(waits.state), said(back.state)) == (None, NOT_READY)
    ready = mic_checked(waits.state, sound.MicChecked("USB", True))
    back = device_list_changed(ready.state, BACK)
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
        assert not back.state[DevicesState].mics_waiting
        assert said(back.state) == ("devices.mic_setup_running", {"name": "Usb"})


def test_each_mic_that_waited_is_answered() -> None:
    assert SETTING_UP.effects == (FAILED.of,)
    choice = ChooseDevices(mic="Desk").apply(SETTING_UP.state)
    assert isinstance(choice.reply_on, sound.OpenDevices)
    away = device_list_changed(choice.state, ONLY_THE_DEFAULT)
    desk = devices_opened(away.state, replace(REOPENED, of=choice.reply_on, mic="Desk"))
    waits = mic_checked(desk.state, sound.MicChecked("Desk", False))
    setup = (sound.RunMicSetup("Desk"),)
    failed = mic_setup_ended(waits.state, FAILED)
    assert said(waits.state) == ("devices.mic_setup_running", {"name": "Usb"})
    assert said(failed.state) is None
    back = device_list_changed(failed.state, BACK)
    assert (back.effects, said(back.state)) == (setup, NOT_READY)
    ended = mic_setup_ended(waits.state, SUCCEEDED)
    assert ended.effects == (DEFAULTS, sound.CheckDevices(False))
    opened = devices_opened(ended.state, REOPENED)
    ready = mic_checked(opened.state, FILTERED)
    assert waits.effects == failed.effects == opened.effects == ready.effects == ()
    assert device_list_changed(ready.state, BACK).effects == setup
