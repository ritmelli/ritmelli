from dataclasses import replace

from ritmelli.features.devices import on_device_list_waiting_test as w
from ritmelli.features.devices import on_devices_opened_no_mic_test as alone
from ritmelli.features.devices.on_devices_failed import devices_failed
from ritmelli.features.devices.on_filter_reader_lost_test import LOST
from ritmelli.features.devices.on_waited import waited
from ritmelli.features.devices.on_waited_test import ENDED
from ritmelli.kernel import State
from ritmelli.ports.sound_device.effects import (
    NO_MICROPHONE,
    DeviceListChanged,
    DevicesFailed,
)

CABLE = alone.CABLE
DESK = replace(alone.ALONE, active_mic="Mic", inputs=("Mic",), default_input="Mic")
PHONES = DeviceListChanged((), ("Phones", "Speakers"), None, "Phones")
SPEAKERS = DeviceListChanged((), ("Speakers",), None, "Speakers")
NOTHING = DeviceListChanged((), (), None, None)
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
        in_a_cable = replace(phones, default_output="CABLE Input")
        assert _after(DESK, speakers, more) == [OPENS, ()]
        assert _after(named, speakers) == [OPENS]
        assert _after(alone.ALONE, phones, in_a_cable, speakers) == [(), (), OPENS]
        assert _after(DESK, speakers, phones) == [OPENS, OPENS]
    closed = replace(alone.ALONE, active_headphones=None, outputs=())
    assert _after(closed, SPEAKERS) == [OPENS]
    assert _after(replace(closed, list_read=False), SPEAKERS) == [()]
    capitals = replace(PHONES, outputs=("PHONES",), default_output="PHONES")
    chosen = replace(alone.ALONE, chosen_headphones="phones")
    again = replace(w.DEFAULTS, headphones="phones")
    assert _after(chosen, PHONES, capitals) == [(), (again,)]


def test_the_microphone_that_leaves_cuts_no_music_and_the_deck_says_who_hears() -> None:
    left = w.device_list_changed(State().put(DESK), PHONES)
    assert (left.effects, w.said(left.state)) == ((), alone.NO_MIC)
    assert left.state[w.DevicesState].active_mic is None
    opened_late = replace(DESK, inputs=(), reader_lost=True)
    told = waited(State().put(opened_late), replace(ENDED, of=LOST)).state
    assert (told[w.DevicesState].active_mic, w.said(told)) == (None, alone.NO_MIC)
    two = replace(opened_late, inputs=("Usb",))
    assert w.said(waited(State().put(two), replace(ENDED, of=LOST)).state) is None
    cable = replace(DESK, active_mic=CABLE, inputs=(CABLE,))
    silent = replace(DESK, chosen_headphones="", active_headphones=None)
    only_a_cable = replace(PHONES, inputs=(CABLE,))
    for devices in cable, silent:
        kept = w.device_list_changed(State().put(devices), only_a_cable)
        assert (kept.effects, w.said(kept.state)) == ((), None)
        assert kept.state[w.DevicesState].active_mic == devices.active_mic


def test_the_output_that_leaves_too_is_opened_once_to_say_what_the_pc_lacks() -> None:
    named = replace(alone.ALONE, chosen_mic="Mic", chosen_headphones="Phones")
    for devices in alone.ALONE, named:
        gone = w.device_list_changed(State().put(devices), NOTHING)
        [asked] = gone.effects
        assert isinstance(asked, w.sound.OpenDevices)
        refused = devices_failed(gone.state, DevicesFailed(asked, "no such device"))
        assert w.said(refused.state) == ("devices.unopened", {"detail": NO_MICROPHONE})
        assert waited(gone.state, ENDED).effects == ()
        unread = replace(gone.state[w.DevicesState], list_read=False)
        unread = replace(unread, active_headphones=None)
        assert len(waited(State().put(unread), ENDED).effects) == 1
    assert _after(DESK, NOTHING) == [()]


def test_an_output_that_moved_during_a_choice_opens_after_its_answer() -> None:
    lane = "devices.choose_headphones"
    asked = replace(w.DEFAULTS, lane=lane)
    for outputs, moved in ((SPEAKERS, OPENS), (PHONES, ())):
        choosing = State().put(replace(alone.ALONE, choosing=lane, list_reopens=1))
        listed = w.device_list_changed(choosing, outputs)
        answer = w.sound.DevicesOpened(asked, None, "Phones")
        assert w.devices_opened(listed.state, answer).effects[2:] == moved
