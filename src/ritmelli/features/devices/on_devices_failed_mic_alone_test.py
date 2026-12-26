from dataclasses import asdict, replace

import pytest

from ritmelli.features.devices.on_devices_failed import devices_failed
from ritmelli.features.devices.on_devices_opened import devices_opened
from ritmelli.features.devices.on_devices_opened_no_headphones_test import (
    EMPTY,
    HEADSET,
)
from ritmelli.features.devices.on_waited_test import ENDED
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.devices.tuning import LIST_TRIES
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Message, Outcome, State
from ritmelli.ports.sound_device.effects import (
    DevicesFailed,
    DevicesOpened,
    OpenDevices,
)

TRY = OpenDevices("default", "default", lane="devices.retry")
READER = replace(TRY, lane="devices.reader_reopen")
NONE_OPEN = replace(EMPTY, **asdict(HEADSET))
MIC_ALONE = replace(NONE_OPEN, active_mic="Mic")
SAID = Message(
    "devices.unopened_headphones",
    {},
    "Couldn't open the headphones, so the music doesn't play in them. Make sure they're connected and that no recording or audio editing program has taken exclusive control of them.",
)


@pytest.mark.parametrize(
    ("asked", "before"),
    [
        (TRY, replace(MIC_ALONE, active_headphones="Buds")),
        (READER, replace(MIC_ALONE, reader_lost=True, list_reopens=int(LIST_TRIES))),
    ],
)
def test_default_headphones_that_refuse_to_open_say_so_and_the_microphone_opens_alone(
    asked: OpenDevices, before: DevicesState
) -> None:
    closed = replace(before, active_mic=None, active_headphones=None)
    alone = replace(asked, headphones=None)
    refused = devices_failed(State().put(before), DevicesFailed(asked, "busy"))
    assert refused == Outcome(State().put(closed), effects=(alone,))
    opened = devices_opened(refused.state, DevicesOpened(alone, "Mic", None))
    assert opened.state[PlaybackState].error == SAID
    mic_held = devices_failed(refused.state, DevicesFailed(alone, "busy"))
    error = mic_held.state[PlaybackState].error
    assert error is not None and error.key == "devices.unopened"


def test_a_refused_choice_opens_the_devices_from_before_or_the_microphone_alone() -> (
    None
):
    picked = OpenDevices("Usb", "default", lane="devices.choose_mic")
    choice = devices_failed(State().put(MIC_ALONE), DevicesFailed(picked, "busy"))
    before, alone = OpenDevices("default", "default"), OpenDevices("default", None)
    assert choice.effects == (before,)
    held = devices_failed(choice.state, DevicesFailed(before, "busy"))
    assert held.effects == (alone,)
    assert devices_failed(held.state, DevicesFailed(alone, "busy")).effects == (
        ENDED.of,
    )


@pytest.mark.parametrize(
    "before",
    [
        replace(MIC_ALONE, chosen_headphones="Phones"),
        replace(MIC_ALONE, inputs=("Cable Out",)),
        replace(MIC_ALONE, choosing="devices.choose_mic"),
    ],
)
def test_any_other_refused_open_waits_and_asks_for_no_microphone_alone(
    before: DevicesState,
) -> None:
    refused = devices_failed(State().put(before), DevicesFailed(TRY, "busy"))
    assert refused.effects == (ENDED.of,)
