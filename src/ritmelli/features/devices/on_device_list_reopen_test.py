from dataclasses import replace

from ritmelli.features.devices import on_device_list_waiting_test as w
from ritmelli.features.devices.choose_devices import ChooseDevices
from ritmelli.features.devices.on_devices_failed import devices_failed
from ritmelli.features.devices.on_waited import waited
from ritmelli.features.devices.tuning import LIST_TRIES
from ritmelli.features.voice.state import VoiceState
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.ports.sound_device.effects import CheckDevices, DevicesFailed, OpenDevices

PHONES = replace(w.HEADPHONES, headphones="Phones")
REOPEN = OpenDevices("default", "Phones")
RECORDED = CheckDevices(only_recorded=True)
TIMEOUT = replace(w.FAILED, of=w.sound.RunMicSetup("Desk"))


def _away(chosen: str = "default", *, preparing_desk: bool = False) -> w.State:
    desk = w.sound.MicChecked(TIMEOUT.of.mic, False)
    start = w.mic_checked(w.State(), desk).state if preparing_desk else w.LISTED
    changing = replace(start[w.DevicesState], chosen_mic=chosen, choosing=PHONES.lane)
    muted = start.put(VoiceState(muted=True)).put(changing)
    away = w.device_list_changed(muted, w.NO_MIC)
    return w.devices_opened(away.state, replace(w.REOPENED, of=PHONES)).state


def _opened(state: w.State, mic: str = "Usb") -> w.State:
    done = w.devices_opened(state, w.sound.DevicesOpened(REOPEN, mic, "Phones"))
    assert not done.effects
    return done.state


def test_a_working_filter_on_return_keeps_the_one_open_with_voice_muted() -> None:
    back = w.device_list_changed(_away(preparing_desk=True), w.BACK)
    late = w.mic_checked(back.state, w.UNFILTERED)
    failed = w.mic_setup_ended(_opened(late.state), TIMEOUT)
    choice = ChooseDevices(headphones="Buds").apply(failed.state)
    both = replace(w.BACK, outputs=("Phones", "Buds"))
    later = w.device_list_changed(choice.state, both)
    assert back.effects == (REOPEN,) and not late.effects
    assert failed.effects == later.effects == ()
    checked = w.mic_checked(later.state, w.FILTERED)
    assert checked.effects == (RECORDED,)
    assert w.said(checked.state) == ("devices.mic_not_ready", {"name": "Desk"})
    devices = checked.state[w.DevicesState]
    assert devices.active_mic == "Usb" and checked.state[VoiceState].muted
    assert not devices.mics_waiting and devices.mic_setup_for == ("Desk",)


def test_a_missing_choice_and_a_missing_filter_ask_for_setup_once() -> None:
    waits = w.mic_checked(_away("Desk"), w.UNFILTERED)
    back = w.device_list_changed(waits.state, w.BACK)
    assert waits.effects == () and back.effects == (REOPEN,)
    opened = _opened(back.state)
    assert w.said(opened) == ("devices.missing_mic", {"name": "Desk", "given": "Usb"})
    checked = w.mic_checked(opened, w.UNFILTERED)
    assert checked.effects == (w.FAILED.of,)
    assert not checked.state[w.DevicesState].mics_waiting
    assert w.said(w.mic_setup_ended(checked.state, w.FAILED).state) == w.NOT_READY


def test_only_the_last_open_answers_the_waiting_mic() -> None:
    waits = w.mic_checked(_away(), w.UNFILTERED).state
    desk = replace(w.BACK, inputs=("Desk",), default_input="Desk")
    first = w.device_list_changed(waits, desk)
    filtered = w.sound.MicChecked("Desk", True)
    last = w.mic_checked(_opened(first.state, "Desk"), filtered)
    assert last.effects == (RECORDED, w.FAILED.of)
    choice = ChooseDevices(headphones="Buds").apply(waits)
    refused = devices_failed(choice.state, DevicesFailed(w.HEADPHONES, "busy"))
    both = replace(w.BACK, inputs=("Desk", "Usb"))
    for older in first, refused:
        back = w.device_list_changed(older.state, both)
        assert older.effects == back.effects == (REOPEN,)
        ready = w.mic_checked(_opened(back.state, "Desk"), filtered)
        assert ready.effects == (RECORDED,)
        assert w.mic_checked(_opened(ready.state), w.FILTERED).effects == ()


def test_a_return_that_runs_out_of_tries_still_prepares_the_mic() -> None:
    waits = w.mic_checked(_away(preparing_desk=True), w.UNFILTERED)
    back = w.device_list_changed(waits.state, w.BACK)
    end = devices_failed(back.state, DevicesFailed(REOPEN, "busy"))
    for _ in range(1, int(LIST_TRIES)):
        (wait,) = end.effects
        assert isinstance(wait, Wait)
        retry = waited(end.state, Waited(wait, ""))
        (again,) = retry.effects
        assert isinstance(again, OpenDevices)
        timeout = w.mic_setup_ended(retry.state, TIMEOUT)
        opened = w.devices_opened(timeout.state, replace(w.REOPENED, of=again))
        assert timeout.effects == opened.effects == ()
        assert "Usb" in opened.state[w.DevicesState].mics_waiting
        assert w.mic_checked(opened.state, w.FILTERED).effects == (RECORDED,)
        end = devices_failed(retry.state, DevicesFailed(again, "busy"))
    assert end.effects == (w.FAILED.of,) and not end.state[w.DevicesState].mics_waiting
