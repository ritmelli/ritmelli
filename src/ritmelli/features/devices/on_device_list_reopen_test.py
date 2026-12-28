from dataclasses import replace

from ritmelli.features.devices.on_device_list_changed import device_list_changed
from ritmelli.features.devices.on_device_list_changed_test import NO_MIC
from ritmelli.features.devices.on_device_list_waiting_test import (
    BACK,
    FAILED,
    FILTERED,
    NO_INPUT,
    UNFILTERED,
    said,
)
from ritmelli.features.devices.on_devices_failed import devices_failed
from ritmelli.features.devices.on_devices_opened import devices_opened
from ritmelli.features.devices.on_mic_checked import mic_checked
from ritmelli.features.devices.on_mic_setup_ended import mic_setup_ended
from ritmelli.features.devices.on_waited import waited
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.voice.state import VoiceState
from ritmelli.kernel import State
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.ports.sound_device.effects import (
    CheckDevices,
    DevicesFailed,
    DevicesOpened,
    MicChecked,
    OpenDevices,
    RunMicSetup,
)


def _returned(chosen: str) -> tuple[State, OpenDevices]:
    phones = OpenDevices("default", "Phones", lane="devices.choose_headphones")
    changing = replace(
        NO_INPUT, inputs=("Usb",), chosen_mic=chosen, choosing=phones.lane
    )
    muted = State().put(VoiceState(muted=True)).put(changing)
    away = device_list_changed(muted, NO_MIC)
    opened = devices_opened(away.state, DevicesOpened(phones, "Usb", "Phones"))
    waits = mic_checked(opened.state, UNFILTERED)
    back = device_list_changed(waits.state, BACK)
    assert waits.effects == ()
    assert back.effects == (OpenDevices("default", "Phones"),)
    (asked,) = back.effects
    assert isinstance(asked, OpenDevices)
    return back.state, asked


def test_a_working_filter_on_return_keeps_the_one_open_with_voice_muted() -> None:
    back, asked = _returned("default")
    later = device_list_changed(back, replace(BACK, outputs=("Phones", "Buds")))
    opened = devices_opened(later.state, DevicesOpened(asked, "Usb", "Phones"))
    checked = mic_checked(opened.state, FILTERED)
    assert later.effects == opened.effects == ()
    assert checked.effects == (CheckDevices(only_recorded=True),)
    devices = checked.state[DevicesState]
    assert (devices.active_mic, devices.mics_waiting) == ("Usb", ())
    assert checked.state[VoiceState].muted and said(checked.state) is None


def test_a_missing_choice_and_a_missing_filter_ask_for_setup_once() -> None:
    back, asked = _returned("Desk")
    opened = devices_opened(back, DevicesOpened(asked, "Usb", "Phones"))
    checked = mic_checked(opened.state, UNFILTERED)
    assert said(opened.state) == (
        "devices.missing_mic",
        {"name": "Desk", "given": "Usb"},
    )
    assert checked.effects == (FAILED.of,)
    assert checked.state[DevicesState].mics_waiting == ()
    failed = mic_setup_ended(checked.state, FAILED)
    assert said(failed.state) == ("devices.mic_not_ready", {"name": "Usb"})


def test_another_mic_opening_with_its_filter_still_leaves_usb_to_prepare() -> None:
    back, asked = _returned("default")
    opened = devices_opened(back, DevicesOpened(asked, "Desk", "Phones"))
    checked = mic_checked(opened.state, MicChecked("Desk", True))
    assert checked.effects == (CheckDevices(only_recorded=True), RunMicSetup("Usb"))
    assert said(checked.state) == ("devices.mic_setup_running", {"name": "Usb"})


def test_a_return_that_runs_out_of_tries_still_prepares_the_mic() -> None:
    back, asked = _returned("default")
    failed = devices_failed(back, DevicesFailed(asked, "busy"))
    for _ in range(2):
        (wait,) = failed.effects
        assert isinstance(wait, Wait)
        retry = waited(failed.state, Waited(wait, ""))
        (again,) = retry.effects
        assert isinstance(again, OpenDevices)
        failed = devices_failed(retry.state, DevicesFailed(again, "busy"))
    assert failed.effects == (RunMicSetup("Usb"),)
    assert failed.state[DevicesState].mics_waiting == ()
