from dataclasses import asdict, replace

import pytest

from ritmelli.features.devices.on_devices_failed import devices_failed
from ritmelli.features.devices.on_devices_opened_no_headphones_test import (
    EMPTY,
    HEADSET,
)
from ritmelli.features.devices.on_waited_test import ENDED
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.devices.tuning import LIST_TRIES
from ritmelli.kernel import Outcome, State
from ritmelli.ports.sound_device.effects import DevicesFailed, OpenDevices

TRY = OpenDevices("default", "default", lane="devices.retry")
NONE_OPEN = replace(EMPTY, **asdict(HEADSET))
MIC_ALONE = replace(NONE_OPEN, active_mic="Mic")


def test_the_last_try_for_the_headphones_when_refused_brings_the_microphone_back() -> (
    None
):
    last = replace(MIC_ALONE, list_reopens=int(LIST_TRIES))
    refused = devices_failed(State().put(last), DevicesFailed(TRY, "busy"))
    alone = replace(TRY, headphones=None)
    closed = State().put(replace(last, active_mic=None))
    assert refused == Outcome(closed, effects=(alone,))


@pytest.mark.parametrize(
    "before",
    [
        NONE_OPEN,
        replace(MIC_ALONE, active_headphones="Phones"),
        replace(MIC_ALONE, inputs=("Cable Out",)),
        replace(MIC_ALONE, choosing="devices.choose_mic"),
    ],
)
def test_any_other_refused_open_waits_and_asks_for_no_microphone_alone(
    before: DevicesState,
) -> None:
    refused = devices_failed(State().put(before), DevicesFailed(TRY, "busy"))
    assert refused.effects == (ENDED.of,)
