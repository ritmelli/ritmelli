import pytest

from ritmelli.features.devices.on_device_list_changed import device_list_changed
from ritmelli.features.devices.on_devices_failed import devices_failed
from ritmelli.features.devices.on_waited import waited
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import Outcome, Result, State
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.ports.sound_device.effects import (
    DeviceListChanged,
    DevicesFailed,
    OpenDevices,
)

OPEN = DevicesState(active_mic="Mic", active_headphones="Phones", list_read=True)
MOVED = DeviceListChanged(("Mic",), ("Buds",), "Mic", "Buds")
CHOICE = OpenDevices("Gone", "default", lane="devices.choose_mic")
CHOOSING = DevicesState(list_reopens=1, choosing=CHOICE.lane)


@pytest.mark.parametrize(
    ("done", "opens"),
    [
        (device_list_changed(State().put(OPEN), MOVED), 3),
        (devices_failed(State().put(CHOOSING), DevicesFailed(CHOICE, "gone")), 4),
    ],
)
def test_a_list_opens_three_times_and_a_refused_choice_tries_three_after_its_way_back(
    done: Outcome[Result], opens: int
) -> None:
    asked = 0
    while done.effects:
        (effect,) = done.effects
        if isinstance(effect, Wait):
            done = waited(done.state, Waited(effect, "2026-01-01T00:00:00+00:00"))
        else:
            assert isinstance(effect, OpenDevices)
            asked += 1
            done = devices_failed(done.state, DevicesFailed(effect, "busy"))
    assert asked == opens
