from dataclasses import replace

import pytest

from ritmelli.features.devices import on_device_list_waiting_test as w
from ritmelli.features.devices.on_device_list_changed import device_list_changed
from ritmelli.features.devices.on_device_list_reopen_test import DESK
from ritmelli.features.devices.on_devices_failed import devices_failed
from ritmelli.features.devices.on_devices_opened import devices_opened
from ritmelli.features.devices.on_waited import waited
from ritmelli.features.devices.on_waited_test import ENDED
from ritmelli.features.devices.ops.track_open import CHECKING, OPENING
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.devices.tuning import LIST_TRIES
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Message, Outcome, Result, State
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.ports.sound_device.effects import (
    DeviceListChanged,
    DevicesFailed,
    DevicesOpened,
    OpenDevices,
)

OPEN = DevicesState(active_mic="Mic", active_headphones="Phones", list_read=True)
MOVED = DeviceListChanged(("Mic",), ("Buds",), "Mic", "Buds")
REFUSED = DevicesFailed(OpenDevices("Gone", None, lane="devices.choose_mic"), "gone")
CHOOSING = DevicesState(list_reopens=1, choosing="devices.choose_mic")
CROSSED = DevicesState(list_reopens=1, choosing="devices.choose_headphones")
MISSING = replace(w.LISTED[DevicesState], chosen_mic="Cam", chosen_headphones="Buds")
BUSY = DevicesFailed(w.DEFAULTS, "busy")
OPENED = DevicesOpened(w.DEFAULTS, "Usb", None)
RETRIED = replace(OPENED, of=replace(w.DEFAULTS, lane="devices.retry"))
BUDS = replace(OPENED, of=replace(w.DEFAULTS, headphones="Buds"), headphones="Buds")
USB = Message(
    "devices.missing_both.used.none", {"name": "Usb"}, '"Usb" and no headphones'
)
CAM = {"name": "Cam", "given": "Usb"}
NO_BUDS = {"name": "Buds"}
PHONES = {"name": "Buds", "given": "Phones"}
BOTH = ("devices.missing_both", {"name": "Cam", "given": "Buds", "used": USB})


@pytest.mark.parametrize(
    ("done", "opens"),
    [
        (device_list_changed(State().put(OPEN), MOVED), LIST_TRIES),
        (devices_failed(State().put(CHOOSING), REFUSED), LIST_TRIES + 1),
        (devices_failed(State().put(CROSSED), REFUSED), 0),
    ],
)
def test_a_list_or_last_refusal_tries_again(done: Outcome[Result], opens: int) -> None:
    asked = 0
    while done.effects:
        (effect,) = done.effects
        if isinstance(effect, Wait):
            done = waited(done.state, Waited(effect, "2026-01-01T00:00:00+00:00"))
        else:
            assert isinstance(effect, OpenDevices)
            asked += effect.headphones is not None
            done = devices_failed(done.state, DevicesFailed(effect, "busy"))
    assert asked == opens


def _moved_twice(
    state: State, output: str = "Phones", asked: OpenDevices = w.DEFAULTS
) -> State:
    first = device_list_changed(state, replace(DESK, outputs=(output,)))
    last = device_list_changed(first.state, replace(w.BACK, outputs=(output,)))
    assert first.effects == last.effects == (asked,)
    return last.state


def test_an_open_with_a_newer_one_on_its_way_brings_no_message_to_the_deck() -> None:
    asked = _moved_twice(w.LISTED.put(MISSING))
    marked = replace(asked[DevicesState], mics_waiting=(OPENING, CHECKING))
    refused = devices_failed(asked, BUSY)
    closed = replace(marked, active_mic=None, active_headphones=None)
    assert refused == Outcome(asked.put(closed), effects=(ENDED.of,))
    spent = replace(asked[DevicesState], list_reopens=LIST_TRIES)
    left = replace(closed, list_reopens=LIST_TRIES, mics_waiting=(OPENING,))
    assert devices_failed(asked.put(spent), BUSY) == Outcome(asked.put(left))
    opened = devices_opened(asked, OPENED)
    assert opened == Outcome(asked.put(replace(marked, active_headphones=None)))
    alone = devices_failed(refused.state, BUSY)
    last = devices_failed(alone.state, replace(BUSY, of=OpenDevices("default", None)))
    assert w.said(last.state) == ("devices.unopened", {"detail": "busy"})
    crossed = _moved_twice(waited(last.state, ENDED).state)
    assert w.said(devices_opened(crossed, OPENED).state) is None
    assert w.said(devices_opened(crossed, RETRIED).state) == BOTH
    missing = devices_opened(opened.state, OPENED).state
    stays = devices_opened(_moved_twice(missing), OPENED).state
    assert w.said(missing) == w.said(stays) == BOTH
    back = devices_opened(_moved_twice(missing, "Buds", BUDS.of), BUDS).state
    settled = devices_opened(back, BUDS).state
    again = devices_opened(_moved_twice(settled), OPENED).state
    assert w.said(back) == w.said(again) == ("devices.missing_mic", CAM)
    in_use = _moved_twice(settled)
    assert w.said(in_use) == ("devices.missing_mic", CAM)
    assert w.said(devices_failed(in_use, BUSY).state) is None
    other = in_use.put(w.PREPARING[PlaybackState])
    kept = devices_failed(other, BUSY).state
    assert kept[PlaybackState] == other[PlaybackState]
    gone = devices_opened(w.LISTED.put(MISSING), replace(RETRIED, mic="Cam")).state
    away = devices_opened(_moved_twice(gone), OPENED).state
    assert w.said(gone) == w.said(away) == ("devices.missing_headphones_none", NO_BUDS)
    phones = replace(OPENED, headphones="Phones")
    given = devices_opened(
        w.LISTED.put(MISSING), replace(RETRIED, mic="Cam", headphones="Phones")
    ).state
    follows = devices_opened(_moved_twice(given), phones).state
    assert w.said(given) == w.said(follows) == ("devices.missing_headphones", PHONES)
    for named in settled, missing, gone, given:
        in_use = _moved_twice(named)
        assert w.said(in_use) == w.said(named) is not None
        assert w.said(devices_failed(in_use, BUSY).state) is None
    other = _moved_twice(given).put(w.PREPARING[PlaybackState])
    kept = devices_failed(other, BUSY).state
    assert kept[PlaybackState] == other[PlaybackState]
    here = devices_opened(_moved_twice(gone, "Buds", BUDS.of), BUDS).state
    assert w.said(here) is None
