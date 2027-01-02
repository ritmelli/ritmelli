from dataclasses import replace

from ritmelli.audio.effects import FilterReaderBack, FilterReaderLost
from ritmelli.features.devices.choose_devices import ChooseDevices
from ritmelli.features.devices.on_device_list_changed import device_list_changed
from ritmelli.features.devices.on_devices_opened import devices_opened
from ritmelli.features.devices.on_filter_reader_back import filter_reader_back
from ritmelli.features.devices.on_filter_reader_lost import filter_reader_lost
from ritmelli.features.devices.on_waited import waited
from ritmelli.features.devices.ops.track_open import OPENING
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.ports.sound_device.effects import (
    DeviceListChanged,
    DevicesOpened,
    OpenDevices,
)
from ritmelli.testing import run

OPEN = State().put(DevicesState("Mic", "Phones", "Mic", "Phones", list_read=True))
LOST = Wait(10.0, lane="devices.reader")
AGAIN = Wait(30.0, lane="devices.reader")
ENDED = Waited(AGAIN, "2026-01-01T00:00:00+00:00")
REOPEN = OpenDevices("Mic", "Phones", lane="devices.reader_reopen")
PENDING = (f"{OPENING}{REOPEN.lane}",)


def test_a_lost_reader_opens_the_devices_three_times_and_not_a_fourth() -> None:
    lost = filter_reader_lost(OPEN, FilterReaderLost())
    first = waited(lost.state, Waited(LOST, ENDED.at))
    second = waited(first.state, ENDED)
    third = waited(second.state, ENDED)
    steps = (lost, first, second, third)
    assert [step.effects for step in steps] == [
        (LOST,),
        (REOPEN, AGAIN),
        (REOPEN, AGAIN),
        (REOPEN,),
    ]
    assert third.state[DevicesState].reader_reopens == 3


def test_a_reader_back_ends_the_count_so_its_wait_opens_nothing() -> None:
    lost = filter_reader_lost(OPEN, FilterReaderLost()).state
    for before in (lost, waited(lost, ENDED).state):
        back = filter_reader_back(before, FilterReaderBack())
        pending = PENDING if before is not lost else ()
        after = replace(OPEN[DevicesState], mics_waiting=pending)
        assert waited(back.state, ENDED) == back == Outcome(OPEN.put(after))


def test_a_choice_ends_the_count_while_the_filter_still_reads_nothing() -> None:
    lost = filter_reader_lost(OPEN, FilterReaderLost()).state
    chose = run(waited(lost, ENDED).state, ChooseDevices("Usb"))
    waiting = replace(OPEN[DevicesState], list_reopens=1, choosing="devices.choose_mic")
    assert chose.state == State().put(replace(waiting, mics_waiting=PENDING))


def test_the_loss_that_the_open_of_a_choice_causes_ends_with_its_result() -> None:
    chose = run(OPEN, ChooseDevices("Usb"))
    assert isinstance(chose.reply_on, OpenDevices)
    lost = filter_reader_lost(chose.state, FilterReaderLost()).state
    opened = devices_opened(lost, DevicesOpened(chose.reply_on, "Usb", "Phones"))
    assert waited(opened.state, Waited(LOST, ENDED.at)) == Outcome(opened.state)


def test_only_a_list_change_that_opens_the_devices_ends_the_count() -> None:
    lost = waited(filter_reader_lost(OPEN, FilterReaderLost()).state, ENDED).state
    no_mic = device_list_changed(
        lost, DeviceListChanged((), ("Phones",), None, "Phones")
    )
    usb = device_list_changed(
        no_mic.state, DeviceListChanged(("Usb",), (), "Usb", None)
    )
    listed = replace(OPEN[DevicesState], inputs=("Usb",), default_input="Usb")
    listed = replace(listed, active_mic=None)
    after = replace(listed, list_reopens=1, mics_waiting=(OPENING, *PENDING))
    assert (no_mic.effects, no_mic.state[DevicesState].reader_reopens) == ((), 1)
    assert usb == Outcome(
        no_mic.state.put(after), effects=(OpenDevices("default", "default"),)
    )


def test_a_turn_opens_nothing_while_the_headphones_play_with_no_mic() -> None:
    lost = filter_reader_lost(OPEN, FilterReaderLost()).state[DevicesState]
    mic_gone = replace(
        lost, chosen_headphones="default", outputs=("PHONES", "Speakers")
    )
    mic_there = replace(lost, inputs=("Mic",), outputs=("Phones", "Speakers"))
    both_gone = replace(lost, outputs=("Speakers",))
    last_turn = replace(mic_gone, reader_reopens=2)
    only_a_cable = replace(mic_gone, inputs=("CABLE Output",))
    chosen = replace(only_a_cable, chosen_mic="CABLE Output")
    lists = (mic_gone, mic_there, both_gone, last_turn, only_a_cable, chosen)
    turns = [waited(State().put(listed), ENDED) for listed in lists]
    default = OpenDevices("default", "default", lane="devices.reader_reopen")
    assert [turn.effects for turn in turns] == [
        (AGAIN,),
        (REOPEN, AGAIN),
        (default, AGAIN),
        (),
        (AGAIN,),
        (replace(default, mic="CABLE Output"), AGAIN),
    ]
    assert not turns[0].state[DevicesState].mics_waiting
    counts = [turn.state[DevicesState].reader_reopens for turn in turns]
    assert counts == [1, 1, 1, 3, 1, 1]
