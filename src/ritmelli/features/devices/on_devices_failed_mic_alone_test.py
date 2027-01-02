from dataclasses import asdict, replace

import pytest

from ritmelli.features.devices import on_device_list_waiting_test as w
from ritmelli.features.devices.on_devices_failed import devices_failed
from ritmelli.features.devices.on_devices_opened import devices_opened
from ritmelli.features.devices.on_devices_opened_no_headphones_test import (
    ASKED,
    EMPTY,
    HEADSET,
    RETRY,
)
from ritmelli.features.devices.on_waited import waited
from ritmelli.features.devices.on_waited_test import ENDED
from ritmelli.features.devices.ops.pending_setup import PENDING
from ritmelli.features.devices.ops.track_open import OPENING, track_open
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.sound_device.effects import (
    DevicesFailed,
    DevicesOpened,
    OpenDevices,
)

LOST = replace(EMPTY, reader_lost=True, reader_reopens=1, **asdict(HEADSET))
SET_UP = replace(LOST, list_reopens=1, mics_waiting=("Usb",), mic_setup_for=("Usb",))
MIC_OPEN = replace(SET_UP, active_mic="Mic")
BOTH_OPEN = track_open(replace(MIC_OPEN, active_headphones="Buds"))
ALONE = OpenDevices("default", None)
READER = replace(ASKED, lane="devices.reader_reopen")
NO_PARAMS = dict[str, object]()
HEADPHONES_REFUSED = ("devices.unopened_headphones", NO_PARAMS)


@pytest.mark.parametrize(
    ("asked", "before", "lost"),
    [(ASKED, BOTH_OPEN, (False, 0)), (RETRY, MIC_OPEN, (True, 1))],
)
def test_when_the_default_headphones_refuse_the_mic_opens_alone_and_the_deck_says_so(
    asked: OpenDevices, before: DevicesState, lost: tuple[bool, int]
) -> None:
    refused = devices_failed(State().put(before), DevicesFailed(asked, "busy"))
    assert refused.effects == (ALONE,)
    closed = refused.state[DevicesState]
    assert (closed.active_mic, closed.mics_waiting[0]) == (None, OPENING)
    opened = devices_opened(refused.state, DevicesOpened(ALONE, "Mic", None))
    alone = opened.state[DevicesState]
    assert (alone.reader_lost, alone.reader_reopens) == lost
    assert w.said(opened.state) == HEADPHONES_REFUSED
    assert opened.effects == (ENDED.of,)
    setup = replace(alone, mic_setup_for=(PENDING + "mic",))
    preparing = opened.state.put(setup)
    assert waited(preparing, ENDED) == Outcome(preparing, effects=(ENDED.of,))
    again = waited(opened.state, ENDED)
    assert again.effects == (RETRY,)
    without = devices_opened(again.state, DevicesOpened(RETRY, "Mic", None))
    assert w.said(without.state) == HEADPHONES_REFUSED
    plays = devices_opened(again.state, DevicesOpened(RETRY, "Mic", "Phones"))
    assert (plays.effects, w.said(plays.state)) == ((), None)
    turn = devices_failed(opened.state, DevicesFailed(READER, "busy"))
    assert turn.effects == (ALONE,)
    for headphones, count in ("default", lost), ("", (False, 0)):
        turned = replace(turn.state[DevicesState], chosen_headphones=headphones)
        mic_too = devices_failed(State().put(turned), DevicesFailed(ALONE, "busy"))
        closed = mic_too.state[DevicesState]
        assert (closed.reader_lost, closed.reader_reopens) == count
    by_name = DevicesFailed(replace(asked, mic="Mic"), "busy")
    named = devices_failed(State().put(before), by_name)
    assert named.effects == (OpenDevices("Mic", None),)
    playing = replace(alone, active_headphones="Phones")
    for not_alone in playing, turn.state[DevicesState]:
        closed_again = replace(not_alone, mics_waiting=())
        again_refused = DevicesFailed(READER, "busy")
        assert not devices_failed(State().put(closed_again), again_refused).effects


@pytest.mark.parametrize(
    "before",
    [
        replace(MIC_OPEN, chosen_headphones="Phones"),
        replace(MIC_OPEN, inputs=("Cable Out",), default_input="Cable Out"),
        replace(MIC_OPEN, choosing="devices.choose_mic"),
        replace(MIC_OPEN, mics_waiting=(f"{OPENING}devices.reader_reopen",)),
    ],
)
def test_the_mic_opens_alone_for_no_other_refusal_and_over_no_newer_open(
    before: DevicesState,
) -> None:
    refused = devices_failed(State().put(before), DevicesFailed(RETRY, "busy"))
    assert refused.effects == (ENDED.of,)
