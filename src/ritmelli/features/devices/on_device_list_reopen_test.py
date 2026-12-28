from dataclasses import replace

from ritmelli.features.devices import on_device_list_waiting_test as w
from ritmelli.features.devices.on_devices_failed import devices_failed
from ritmelli.features.devices.on_waited import waited
from ritmelli.features.devices.tuning import LIST_TRIES
from ritmelli.features.voice.state import VoiceState
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.ports.sound_device.effects import CheckDevices, DevicesFailed, OpenDevices

PHONES = replace(w.HEADPHONES, headphones="Phones")
REOPEN = OpenDevices("default", "Phones")
RECORDED = CheckDevices(only_recorded=True)


def _away(chosen: str = "default") -> w.State:
    changing = replace(w.NO_INPUT, chosen_mic=chosen, choosing=PHONES.lane)
    muted = w.State().put(VoiceState(muted=True)).put(changing)
    return w.devices_opened(muted, w.sound.DevicesOpened(PHONES, "Usb", "Phones")).state


def _opened(state: w.State, mic: str = "Usb") -> w.State:
    done = w.devices_opened(state, w.sound.DevicesOpened(REOPEN, mic, "Phones"))
    assert not done.effects
    return done.state


def test_a_working_filter_on_return_keeps_the_one_open_with_voice_muted() -> None:
    back = w.device_list_changed(_away(), w.BACK)
    late = w.mic_checked(back.state, w.UNFILTERED)
    opened = _opened(late.state)
    later = w.device_list_changed(opened, replace(w.BACK, outputs=("Phones", "Buds")))
    assert back.effects == (REOPEN,) and late.effects == later.effects == ()
    checked = w.mic_checked(later.state, w.FILTERED)
    assert checked.effects == (RECORDED,) and w.said(checked.state) is None
    devices = checked.state[w.DevicesState]
    assert devices.active_mic == "Usb" and checked.state[VoiceState].muted
    assert not devices.mics_waiting and not devices.mic_setup_for


def test_a_missing_choice_and_a_missing_filter_ask_for_setup_once() -> None:
    waits = w.mic_checked(_away("Desk"), w.UNFILTERED)
    back = w.device_list_changed(waits.state, w.BACK)
    assert waits.effects == () and back.effects == (REOPEN,)
    opened = _opened(back.state)
    assert w.said(opened) == ("devices.missing_mic", {"name": "Desk", "given": "Usb"})
    checked = w.mic_checked(opened, w.UNFILTERED)
    assert checked.effects == (w.FAILED.of,)
    assert not checked.state[w.DevicesState].mics_waiting
    failed = w.mic_setup_ended(checked.state, w.FAILED)
    assert w.said(failed.state) == ("devices.mic_not_ready", {"name": "Usb"})


def test_only_the_last_open_answers_the_waiting_mic() -> None:
    waits = w.mic_checked(_away(), w.UNFILTERED).state
    desk = replace(w.BACK, inputs=("Desk",), default_input="Desk")
    first = w.device_list_changed(waits, desk)
    filtered = w.sound.MicChecked("Desk", True)
    last = w.mic_checked(_opened(first.state, "Desk"), filtered)
    assert last.effects == (RECORDED, w.FAILED.of)
    buds = replace(waits[w.DevicesState], choosing=w.HEADPHONES.lane)
    refused = devices_failed(waits.put(buds), DevicesFailed(w.HEADPHONES, "busy"))
    both = replace(w.BACK, inputs=("Desk", "Usb"))
    for older in first, refused:
        back = w.device_list_changed(older.state, both)
        assert older.effects == back.effects == (REOPEN,)
        ready = w.mic_checked(_opened(back.state, "Desk"), filtered)
        assert ready.effects == (RECORDED,)
        assert w.mic_checked(_opened(ready.state), w.FILTERED).effects == ()


def test_a_return_that_runs_out_of_tries_still_prepares_the_mic() -> None:
    waits = w.mic_checked(_away(), w.UNFILTERED)
    back = w.device_list_changed(waits.state, w.BACK)
    failed = devices_failed(back.state, DevicesFailed(REOPEN, "busy"))
    for _ in range(1, int(LIST_TRIES)):
        (wait,) = failed.effects
        assert isinstance(wait, Wait)
        retry = waited(failed.state, Waited(wait, ""))
        (again,) = retry.effects
        assert isinstance(again, OpenDevices)
        opened = w.devices_opened(retry.state, replace(w.REOPENED, of=again))
        assert opened.state[w.DevicesState].mics_waiting == ("Usb",)
        failed = devices_failed(retry.state, DevicesFailed(again, "busy"))
    assert failed.effects == (w.FAILED.of,)
    assert not failed.state[w.DevicesState].mics_waiting
