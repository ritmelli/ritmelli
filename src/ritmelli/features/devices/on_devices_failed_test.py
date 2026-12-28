from dataclasses import replace

import pytest

from ritmelli.features.devices.on_devices_failed import devices_failed
from ritmelli.features.devices.ops.answer_waiting import OPENING
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Message, Outcome, Rejected, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.ports.sound_device.effects import DevicesFailed, OpenDevices

OPEN = DevicesState(
    "Mic", "Phones", "Mic", "Phones", reader_lost=True, reader_reopens=1, list_reopens=1
)
CLOSED = State().put(DevicesState("Mic", "Phones", mics_waiting=(OPENING,)))


@pytest.mark.parametrize(
    "lane", ["devices.choose", "devices.choose_mic", "devices.choose_headphones"]
)
def test_a_choice_that_fails_keeps_the_choice_unsaved_and_opens_it_again(
    lane: str,
) -> None:
    asked = OpenDevices("Usb", "Phones", lane=lane)
    waiting = State().put(replace(OPEN, choosing=lane))
    assert devices_failed(waiting, DevicesFailed(asked, "no Usb")) == Outcome(
        CLOSED,
        effects=(OpenDevices("Mic", "Phones"),),
        rejected=Rejected("devices.not_opened", detail="no Usb"),
    )


@pytest.mark.parametrize(
    ("lane", "tried", "lost", "again"),
    [
        ("devices.retry", 2, False, (Wait(2.0, lane="devices.again"),)),
        ("devices.retry", 3, False, ()),
        ("devices.reader_reopen", 0, True, ()),
    ],
)
def test_a_reopen_that_fails_says_so_and_waits_a_turn_while_the_list_has_tries_left(
    lane: str, tried: int, lost: bool, again: tuple[Wait, ...]
) -> None:
    failed = DevicesFailed(OpenDevices("Mic", "Phones", lane=lane), "no Mic")
    counted = State().put(
        DevicesState(
            "Mic", "Phones", "Mic", "Phones", reader_lost=True, list_reopens=tried
        )
    )
    closed = DevicesState("Mic", "Phones", reader_lost=lost, list_reopens=tried)
    said = Message(
        "devices.unopened",
        {"detail": "no Mic"},
        "Couldn't start the audio (no Mic). Make sure the microphone and headphones are connected. If the problem continues, close and reopen Ritmelli.",
    )
    assert devices_failed(counted, failed) == Outcome(
        State().put(closed).put(PlaybackState(error=said)), effects=again
    )
