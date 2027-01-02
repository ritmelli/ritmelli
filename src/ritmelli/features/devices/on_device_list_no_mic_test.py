from dataclasses import replace

from ritmelli.features.devices import on_device_list_waiting_test as w
from ritmelli.features.devices import on_devices_opened_no_mic_test as alone
from ritmelli.features.devices.on_devices_failed import devices_failed
from ritmelli.features.devices.on_filter_reader_lost_test import LOST
from ritmelli.features.devices.on_waited import waited
from ritmelli.features.devices.on_waited_test import ENDED
from ritmelli.features.devices.ops.track_open import CHECKING, OPENING
from ritmelli.features.devices.tuning import SLOW_OPEN_S
from ritmelli.kernel import State
from ritmelli.ports.clock.effects import Wait
from ritmelli.ports.sound_device.effects import (
    NO_MICROPHONE,
    DeviceListChanged,
    DevicesFailed,
)

CABLE = alone.CABLE
DESK = replace(alone.ALONE, active_mic="Mic", inputs=("Mic",), default_input="Mic")
CLOSED = replace(alone.ALONE, active_headphones=None, outputs=())
PHONES = DeviceListChanged((), ("Phones", "Speakers"), None, "Phones")
SPEAKERS = DeviceListChanged((), ("Speakers",), None, "Speakers")
NOTHING = DeviceListChanged((), (), None, None)
ONLY_A_CABLE = replace(PHONES, inputs=(CABLE,), default_input=CABLE)
OPENS = (w.DEFAULTS,)


def _after(devices: w.DevicesState, *lists: DeviceListChanged) -> list[object]:
    state, effects = State().put(devices), list[object]()
    for listed in lists:
        done = w.device_list_changed(state, listed)
        state = done.state
        effects.append(done.effects)
    return effects


def test_with_no_microphone_a_list_opens_only_where_the_music_should_play() -> None:
    one_more = replace(SPEAKERS, outputs=("Speakers", "Tv"))
    named = replace(DESK, chosen_mic="Mic", chosen_headphones="Phones")
    for inputs in ((), (CABLE,)):
        speakers, more, phones = (
            replace(each, inputs=inputs) for each in (SPEAKERS, one_more, PHONES)
        )
        in_a_cable = replace(phones, outputs=(*phones.outputs, "CABLE Input"))
        in_a_cable = replace(in_a_cable, default_output="CABLE Input")
        assert _after(DESK, speakers, more) == [OPENS, ()]
        assert _after(named, speakers) == [OPENS]
        assert _after(alone.ALONE, phones, in_a_cable, speakers) == [(), (), OPENS]
        assert _after(DESK, speakers, phones) == [OPENS, OPENS]
    started = replace(CLOSED, list_read=False)
    assert _after(started, SPEAKERS) == [()]
    assert _after(replace(started, active_mic="Mic"), SPEAKERS) == [OPENS]
    for waiting in ((), ("Usb",), (CHECKING,)):
        late = replace(alone.ALONE, default_output="Speakers", mics_waiting=waiting)
        assert _after(late, one_more) == [OPENS]
    cable_back = replace(alone.ALONE, chosen_mic=CABLE)
    asked = replace(w.DEFAULTS, mic=CABLE)
    assert _after(cable_back, ONLY_A_CABLE) == [(asked,)]
    chosen_back = replace(PHONES, inputs=("Mic",), default_input="Mic")
    both = replace(w.DEFAULTS, mic="Mic", headphones="Phones")
    assert _after(named, NOTHING, chosen_back) == [(), (both,)]
    capitals = replace(PHONES, outputs=("PHONES",), default_output="PHONES")
    chosen = replace(alone.ALONE, chosen_headphones="phones")
    again = replace(w.DEFAULTS, headphones="phones")
    assert _after(chosen, PHONES, capitals) == [(), (again,)]
    in_speakers = replace(chosen, active_headphones="Speakers")
    assert _after(in_speakers, PHONES) == [(again,)]
    unnamed = replace(ONLY_A_CABLE, inputs=(CABLE, ""))
    assert _after(alone.ALONE, ONLY_A_CABLE, unnamed) == [(), OPENS]


def test_the_microphone_that_leaves_cuts_no_music_and_the_deck_says_it() -> None:
    silent_deck = w.device_list_changed(State().put(alone.ALONE), PHONES).state
    assert w.said(silent_deck) is None
    left = w.device_list_changed(State().put(DESK), PHONES)
    assert (left.effects, w.said(left.state)) == ((), alone.NO_MIC)
    assert left.state[w.DevicesState].active_mic is None
    opened_late = replace(DESK, inputs=(), reader_lost=True)
    told = waited(State().put(opened_late), replace(ENDED, of=LOST)).state
    assert (told[w.DevicesState].active_mic, w.said(told)) == (None, alone.NO_MIC)
    two = replace(opened_late, inputs=("Usb",))
    assert w.said(waited(State().put(two), replace(ENDED, of=LOST)).state) is None
    silent = replace(DESK, chosen_headphones="", active_headphones=None)
    kept = w.device_list_changed(State().put(silent), ONLY_A_CABLE)
    assert (kept.effects, w.said(kept.state)) == ((), None)
    assert kept.state[w.DevicesState].active_mic == "Mic"


def test_the_last_output_that_leaves_is_asked_again_so_the_refusal_says_it() -> None:
    named = replace(alone.ALONE, chosen_mic="Mic", chosen_headphones="Phones")
    for devices in alone.ALONE, named:
        gone = w.device_list_changed(State().put(devices), NOTHING)
        [asked] = gone.effects
        assert isinstance(asked, w.sound.OpenDevices)
        refused = devices_failed(gone.state, DevicesFailed(asked, "no such device"))
        assert w.said(refused.state) == ("devices.unopened", {"detail": NO_MICROPHONE})
        now = gone.state[w.DevicesState]
        for left in replace(now, inputs=("Usb",)), replace(now, outputs=("Phones",)):
            busy = devices_failed(State().put(left), DevicesFailed(asked, "busy"))
            assert w.said(busy.state) == ("devices.unopened", {"detail": "busy"})
    assert _after(DESK, NOTHING) == [()]
    only_the_mic = replace(DESK, chosen_mic="Mic", active_headphones=None, outputs=())
    only_a_cable = replace(NOTHING, inputs=(CABLE,))
    assert _after(only_the_mic, only_a_cable, only_a_cable) == [OPENS, ()]
    assert _after(DESK, replace(NOTHING, inputs=(CABLE,))) == [OPENS]
    assert _after(DESK, replace(NOTHING, outputs=("CABLE Input",))) == [OPENS]


def test_a_try_and_the_open_of_a_list_do_not_open_the_devices_twice() -> None:
    started = replace(CLOSED, outputs=("Speakers",), default_output="Speakers")
    opened = waited(State().put(started), ENDED).state
    one_more = replace(SPEAKERS, outputs=("Speakers", "Tv"))
    assert w.device_list_changed(opened, one_more).effects == ()
    mic = replace(SPEAKERS, inputs=("Mic",))
    tried = replace(CLOSED, list_reopens=2)
    later = Wait(SLOW_OPEN_S, lane="devices.again")
    assert _after(tried, mic) == [(*OPENS, later)]
    assert _after(replace(tried, list_read=False, chosen_mic="Usb"), mic) == [OPENS]
    alone_again = replace(alone.ALONE, list_reopens=2)
    assert _after(alone_again, mic) == [OPENS]
    retry = f"{OPENING}devices.retry"
    marked = [replace(CLOSED, mics_waiting=each) for each in (("Usb",), (CHECKING,))]
    again = [waited(State().put(each), ENDED).state for each in marked]
    marks = [each[w.DevicesState].mics_waiting for each in again]
    assert marks == [("Usb", retry), (retry,)]


def test_a_lost_reader_turn_that_fails_with_no_microphone_tries_again_soon() -> None:
    asked = replace(w.DEFAULTS, mic="Mic", lane="devices.reader_reopen")
    lost = replace(alone.ALONE, reader_lost=True)
    mic = replace(lost, inputs=("Mic",))
    left = replace(lost, outputs=(), default_output=None)
    failed = DevicesFailed(asked, "gone")
    states = [State().put(each) for each in (lost, mic, left)]
    effects = [devices_failed(each, failed).effects for each in states]
    assert effects == [(ENDED.of,), (), ()]


def test_an_output_that_moved_during_a_choice_opens_after_its_answer() -> None:
    lane = "devices.choose_headphones"
    asked = replace(w.DEFAULTS, lane=lane)
    mic = replace(PHONES, inputs=("Mic",))
    lists = {SPEAKERS: OPENS, PHONES: (), NOTHING: OPENS, mic: OPENS}
    for now, moved in lists.items():
        before = replace(alone.ALONE, choosing=lane, list_reopens=1, inputs=now.inputs)
        listed = w.device_list_changed(State().put(before), now)
        answer = w.sound.DevicesOpened(asked, None, "Phones")
        assert w.devices_opened(listed.state, answer).effects[2:] == moved
    newer_than_the_list = w.sound.DevicesOpened(asked, None, "Speakers")
    choosing = State().put(replace(alone.ALONE, choosing=lane, list_reopens=1))
    assert w.devices_opened(choosing, newer_than_the_list).effects[2:] == ()
