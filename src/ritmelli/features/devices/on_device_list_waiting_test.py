from dataclasses import replace

from ritmelli.features.devices.on_device_list_changed import device_list_changed
from ritmelli.features.devices.on_device_list_changed_test import NO_MIC
from ritmelli.features.devices.on_devices_opened import devices_opened
from ritmelli.features.devices.on_mic_checked import mic_checked
from ritmelli.features.devices.on_mic_setup_ended import mic_setup_ended
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.ops.load import load
from ritmelli.features.playback.ops.started_test import ONE
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.sound_device.effects import (
    DeviceListChanged,
    DevicesOpened,
    MicChecked,
    MicSetupEnded,
    OpenDevices,
    RunMicSetup,
)

NO_INPUT = DevicesState(
    active_mic="Usb", outputs=("Phones",), default_output="Phones", list_read=True
)
ONLY_THE_DEFAULT = DeviceListChanged((), ("Phones",), "Usb", "Phones")
BACK = replace(ONLY_THE_DEFAULT, inputs=("Usb",))
UNFILTERED = MicChecked("Usb", False)
FILTERED = MicChecked("Usb", True)
FAILED = MicSetupEnded(RunMicSetup("Usb"), "the task ran past 92 s")
SUCCEEDED = replace(FAILED, error=None)


def said(state: State) -> tuple[str, object] | None:
    error = state[PlaybackState].error
    return None if error is None else (error.key, error.params)


def test_a_mic_needs_setup_on_return_unless_a_new_check_finds_the_filter() -> None:
    waits = mic_checked(State().put(NO_INPUT), UNFILTERED)
    first = device_list_changed(waits.state, ONLY_THE_DEFAULT)
    back = device_list_changed(first.state, BACK)
    song = errored(back.state, None)
    later = device_list_changed(song, replace(BACK, outputs=("Phones", "Buds")))
    assert (waits.effects, first.effects, said(first.state)) == ((), (), None)
    assert back.effects == (RunMicSetup("Usb"),)
    assert said(back.state) == ("devices.mic_setup_running", {"name": "Usb"})
    assert later.effects == ()
    ready = mic_checked(waits.state, FILTERED)
    returned = device_list_changed(ready.state, BACK)
    assert returned.effects == (OpenDevices("default", "default"),)
    assert said(returned.state) is None


def test_a_setup_that_failed_with_no_input_listed_is_said_once_the_mic_is_back() -> (
    None
):
    listed = State().put(replace(NO_INPUT, inputs=("Usb",)))
    running = mic_checked(listed, UNFILTERED).state
    left = device_list_changed(running, NO_MIC)
    waits = mic_setup_ended(left.state, FAILED)
    first = device_list_changed(waits.state, ONLY_THE_DEFAULT)
    back = device_list_changed(first.state, BACK)
    assert said(left.state) == ("devices.mic_setup_running", {"name": "Usb"})
    assert said(waits.state) is None
    assert said(back.state) == ("devices.mic_not_ready", {"name": "Usb"})


def test_only_a_mic_checked_after_its_setup_is_said_not_ready_once_it_is_back() -> None:
    listed = State().put(replace(NO_INPUT, inputs=("Usb",), mic_setup_for=("Desk",)))
    running = mic_checked(listed, UNFILTERED).state
    left = device_list_changed(running, NO_MIC)
    middle = mic_checked(left.state, UNFILTERED)
    assert middle == Outcome(left.state)
    ended = mic_setup_ended(middle.state, SUCCEEDED)
    waits = mic_checked(ended.state, UNFILTERED)
    first = device_list_changed(waits.state, ONLY_THE_DEFAULT)
    prepared = device_list_changed(ended.state, BACK)
    unprepared = device_list_changed(first.state, BACK)
    assert said(prepared.state) == ("devices.mic_setup_running", {"name": "Usb"})
    assert said(waits.state) is None
    assert said(unprepared.state) == ("devices.mic_not_ready", {"name": "Usb"})
    ready = mic_checked(first.state, FILTERED)
    back = device_list_changed(ready.state, BACK)
    assert (back.effects, said(back.state)) == ((), None)

    loading, _ = load(running, ONE, 0.0, False)
    away = device_list_changed(loading, NO_MIC)
    queued = mic_checked(away.state, UNFILTERED)
    assert queued == Outcome(away.state)
    done = mic_setup_ended(queued.state, SUCCEEDED)
    reopen, _ = done.effects
    assert isinstance(reopen, OpenDevices)
    default = replace(NO_MIC, default_input="Desk")
    poll = device_list_changed(done.state, default)
    opened = devices_opened(poll.state, DevicesOpened(reopen, "Desk", "Phones"))
    checked = mic_checked(opened.state, MicChecked("Desk", True))
    both = device_list_changed(checked.state, replace(default, inputs=("Desk", "Usb")))
    assert (both.effects, said(both.state)) == ((), None)


def test_a_mic_that_waited_is_prepared_also_with_a_choice_on_its_way() -> None:
    chosen = replace(NO_INPUT, chosen_mic="Desk", choosing="devices.choose_mic")
    waits = mic_checked(State().put(chosen), UNFILTERED)
    done = device_list_changed(waits.state, replace(BACK, inputs=("Desk", "Usb")))
    assert done.effects == (RunMicSetup("Usb"),)


def test_each_mic_that_waited_is_answered() -> None:
    desk = mic_checked(State().put(NO_INPUT), MicChecked("Desk", False))
    usb = mic_checked(desk.state, UNFILTERED)
    again = mic_checked(usb.state, MicChecked("USB", False))
    ready = mic_checked(again.state, FILTERED)
    assert ready.state[DevicesState].mics_waiting == ("Desk",)
    failed = mic_setup_ended(ready.state, FAILED)
    first = device_list_changed(failed.state, ONLY_THE_DEFAULT)
    back = device_list_changed(first.state, BACK)
    assert back.effects == (RunMicSetup("Desk"),)
    assert said(back.state) == ("devices.mic_not_ready", {"name": "Usb"})
    prepared = mic_setup_ended(again.state, SUCCEEDED)
    assert prepared.state[DevicesState].mics_waiting == ("Desk",)


def test_loading_a_track_and_changing_headphones_cannot_start_a_second_setup() -> None:
    listed = State().put(replace(NO_INPUT, inputs=("Usb",)))
    first = mic_checked(listed, UNFILTERED)
    loading, _ = load(first.state, ONE, 0.0, False)
    asked = OpenDevices("default", "Buds", lane="devices.choose_headphones")
    opened = devices_opened(loading, DevicesOpened(asked, "Usb", "Buds"))
    second = mic_checked(opened.state, UNFILTERED)
    left = device_list_changed(second.state, NO_MIC)
    failed = mic_setup_ended(left.state, FAILED)
    assert first.effects == (FAILED.of,)
    assert second == Outcome(opened.state)
    assert said(failed.state) is None
    assert failed.state[DevicesState].mics_waiting == ("Usb",)
