from dataclasses import replace

from ritmelli.features.devices import on_device_list_waiting_test as w
from ritmelli.features.devices import on_filter_reader_lost_test as reader
from ritmelli.features.devices.on_devices_failed import devices_failed
from ritmelli.features.devices.on_waited_test import ENDED
from ritmelli.features.devices.ops.track_open import CHECKING
from ritmelli.features.devices.tuning import LIST_TRIES
from ritmelli.ports.sound_device.effects import CheckDevices, DevicesFailed, OpenDevices

RETURNED = reader.FilterReaderBack()
REOPEN = OpenDevices("default", "Phones")
RECORDED = CheckDevices(only_recorded=True)
DESK = replace(w.BACK, inputs=("Desk", "Usb"), default_input="Desk")
TIMEOUT = replace(w.FAILED, of=w.sound.RunMicSetup("Desk"))
READY = w.sound.MicChecked("Desk", True)


def _away(start: w.State) -> w.State:
    choice = reader.ChooseDevices(headphones="Phones").apply(start)
    away = w.device_list_changed(choice.state, w.NO_MIC)
    assert isinstance(choice.reply_on, OpenDevices)
    return _opened(away.state, ask=choice.reply_on)


def _opened(state: w.State, mic: str = "Usb", ask: OpenDevices = REOPEN) -> w.State:
    return w.devices_opened(state, replace(w.REOPENED, of=ask, mic=mic)).state


def test_a_working_filter_on_return_keeps_the_one_open_with_voice_muted() -> None:
    missing = replace(w.PREPARING[w.DevicesState], chosen_mic="Desk")
    back = w.device_list_changed(_away(w.PREPARING.put(missing)), w.BACK)
    late = w.mic_checked(back.state, w.UNFILTERED)
    opened = _opened(late.state)
    assert w.said(opened) == ("devices.missing_mic", {"name": "Desk", "given": "Usb"})
    checked = w.mic_checked(opened, w.UNFILTERED)
    assert checked.effects == (w.FAILED.of,)
    assert w.said(w.mic_setup_ended(checked.state, w.FAILED).state) == w.NOT_READY
    failed = w.mic_setup_ended(opened, TIMEOUT)
    choice = reader.ChooseDevices(headphones="Buds").apply(failed.state)
    later = w.device_list_changed(choice.state, replace(w.BACK, outputs=("Buds",)))
    assert back.effects == (REOPEN,)
    assert late.effects == failed.effects == later.effects == ()
    ok = w.mic_checked(later.state, w.FILTERED)
    assert ok.effects == (RECORDED,)
    assert w.said(ok.state) == ("devices.mic_not_ready", {"name": "Desk"})
    assert ok.state[w.DevicesState].active_mic == "Usb" and ok.state[w.VoiceState].muted


def test_only_the_last_open_answers_the_waiting_mic() -> None:
    waits = w.mic_checked(_away(w.PREPARING), w.UNFILTERED).state
    first = w.device_list_changed(waits, DESK)
    last = w.mic_checked(_opened(first.state, "Desk"), READY)
    assert last.effects == (RECORDED, w.FAILED.of)
    choice = reader.ChooseDevices(headphones="Buds").apply(waits)
    refused = devices_failed(choice.state, DevicesFailed(w.HEADPHONES, "busy"))
    second = w.device_list_changed(first.state, w.BACK)
    for back in second, w.device_list_changed(refused.state, w.BACK):
        assert first.effects == refused.effects == back.effects == (REOPEN,)
        ready = w.mic_checked(_opened(back.state, "Desk"), READY)
        assert ready.effects == (RECORDED,)
        assert w.mic_checked(_opened(ready.state), w.FILTERED).effects == ()
    state, again = second.state, replace(REOPEN, lane="devices.retry")
    for attempt in range(1, int(LIST_TRIES)):
        ask = REOPEN if attempt <= 2 else again
        end = devices_failed(state, DevicesFailed(ask, "busy"))
        retry = reader.waited(end.state, ENDED)
        assert end.effects == (ENDED.of,) and retry.effects == (again,)
        state = retry.state
        if attempt == 1:
            assert not w.mic_checked(_opened(state), w.UNFILTERED).effects
    assert w.mic_checked(state, w.UNFILTERED) == w.Outcome(state)
    timeout = w.mic_setup_ended(state, TIMEOUT)
    ready = w.mic_checked(_opened(timeout.state, ask=again), w.FILTERED)
    assert not timeout.effects and ready.effects == (RECORDED,)
    assert devices_failed(state, DevicesFailed(again, "busy")).effects == (w.FAILED.of,)


def test_reader_recovery_waits_for_the_check_or_the_last_failure() -> None:
    named = replace(w.LISTED[w.DevicesState], chosen_headphones="Phones")
    chosen = w.LISTED.put(named)
    lost = reader.filter_reader_lost(chosen, reader.FilterReaderLost())
    first = reader.waited(lost.state, reader.ENDED)
    ask = replace(REOPEN, lane=reader.REOPEN.lane)
    away = w.device_list_changed(first.state, w.NO_MIC)
    reply = w.sound.DevicesOpened(ask, "Usb", None)
    waits = w.mic_checked(w.devices_opened(away.state, reply).state, w.UNFILTERED)
    partial = w.device_list_changed(waits.state, w.ONLY_THE_DEFAULT)
    second = reader.waited(partial.state, reader.ENDED)
    back = w.device_list_changed(second.state, w.BACK)
    assert first.effects == second.effects == (ask, reader.AGAIN)
    assert waits.effects == partial.effects == back.effects == ()
    opened = w.devices_opened(back.state, reply)
    active = reader.filter_reader_back(opened.state, RETURNED)
    ready = w.mic_checked(active.state, w.FILTERED)
    assert opened.effects == active.effects == () and ready.state[w.VoiceState].muted
    assert ready.effects == (RECORDED,) and not ready.state[w.DevicesState].mics_waiting
    refused = DevicesFailed(ask, "busy")
    failed = devices_failed(back.state, refused)
    assert not failed.effects
    up = reader.filter_reader_back(failed.state, RETURNED)
    assert up.effects == (w.FAILED.of,) and not up.state[w.DevicesState].reader_lost
    stopped = reader.filter_reader_back(back.state, RETURNED)
    assert devices_failed(stopped.state, refused).effects == (w.FAILED.of,)
    last = reader.waited(failed.state, reader.ENDED)
    assert devices_failed(last.state, refused).effects == (w.FAILED.of,)


def test_a_superseded_choice_clears_only_its_own_old_result() -> None:
    ended = w.mic_setup_ended(w.SETTING_UP.state, replace(w.FAILED, error=None))
    prepared = w.mic_checked(_opened(ended.state, ask=w.DEFAULTS), w.FILTERED).state
    for start in w.LISTED, w.SETTING_UP.state, prepared:
        waits = w.mic_checked(_away(start), w.UNFILTERED)
        back = w.device_list_changed(waits.state, DESK)
        closed = devices_failed(back.state, DevicesFailed(REOPEN, "busy")).state
        assert reader.filter_reader_back(closed, RETURNED) == w.Outcome(closed)
        usb = reader.ChooseDevices(mic="Usb").apply(closed)
        desk = reader.ChooseDevices(mic="Desk").apply(usb.state)
        late = w.mic_checked(desk.state, w.FILTERED)
        assert late.state[w.DevicesState].mics_waiting == (CHECKING,)
        assert w.mic_checked(late.state, w.UNFILTERED) == w.Outcome(late.state)
        assert isinstance(desk.reply_on, OpenDevices)
        ready = w.mic_checked(_opened(late.state, "Desk", desk.reply_on), READY)
        assert ready.effects == (() if start is prepared else (RECORDED,))
        assert w.said(ready.state) is None
        if start is w.SETTING_UP.state:
            assert w.said(w.mic_setup_ended(ready.state, w.FAILED).state) is None
