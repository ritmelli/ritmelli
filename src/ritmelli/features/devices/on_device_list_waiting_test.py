from dataclasses import replace

from ritmelli.features.devices.on_device_list_changed import device_list_changed
from ritmelli.features.devices.on_device_list_changed_test import NO_MIC
from ritmelli.features.devices.on_mic_checked import mic_checked
from ritmelli.features.devices.on_mic_setup_ended import mic_setup_ended
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import State
from ritmelli.ports.sound_device.effects import (
    DeviceListChanged,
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
    back = device_list_changed(waits.state, BACK)
    assert said(left.state) == ("devices.mic_setup_running", {"name": "Usb"})
    assert said(waits.state) is None
    assert said(back.state) == ("devices.mic_not_ready", {"name": "Usb"})


def test_only_a_mic_checked_after_its_setup_is_said_not_ready_once_it_is_back() -> None:
    listed = State().put(replace(NO_INPUT, inputs=("Usb",), mic_setup_for=("Desk",)))
    running = mic_checked(listed, UNFILTERED).state
    left = device_list_changed(running, NO_MIC)
    middle = mic_checked(left.state, UNFILTERED)
    ended = mic_setup_ended(middle.state, replace(FAILED, error=None))
    waits = mic_checked(ended.state, UNFILTERED)
    prepared, unprepared = (device_list_changed(s.state, BACK) for s in (ended, waits))
    assert said(prepared.state) == ("devices.mic_setup_running", {"name": "Usb"})
    assert said(waits.state) is None
    assert said(unprepared.state) == ("devices.mic_not_ready", {"name": "Usb"})
    first = device_list_changed(waits.state, ONLY_THE_DEFAULT)
    ready = mic_checked(first.state, FILTERED)
    back = device_list_changed(ready.state, BACK)
    assert (back.effects, said(back.state)) == ((), None)


def test_a_mic_that_waited_is_prepared_also_with_a_choice_on_its_way() -> None:
    chosen = replace(NO_INPUT, chosen_mic="Desk", choosing="devices.choose_mic")
    waits = mic_checked(State().put(chosen), UNFILTERED)
    done = device_list_changed(waits.state, replace(BACK, inputs=("Desk", "Usb")))
    assert done.effects == (RunMicSetup("Usb"),)


def test_each_mic_that_waited_is_answered() -> None:
    usb = mic_checked(State().put(NO_INPUT), UNFILTERED)
    desk = mic_checked(usb.state, MicChecked("Desk", False))
    again = mic_checked(desk.state, MicChecked("USB", False))
    ready = mic_checked(again.state, FILTERED)
    assert ready.state[DevicesState].mics_waiting == ("Desk",)
    failed = mic_setup_ended(ready.state, FAILED)
    back = device_list_changed(failed.state, BACK)
    assert back.effects == (OpenDevices("default", "default"), RunMicSetup("Desk"))
    assert said(back.state) == ("devices.mic_not_ready", {"name": "Usb"})
