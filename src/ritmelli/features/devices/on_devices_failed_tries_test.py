import pytest

from ritmelli.features.devices.on_device_list_changed import device_list_changed
from ritmelli.features.devices.on_devices_failed import devices_failed
from ritmelli.features.devices.on_waited import waited
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.devices.tuning import LIST_TRIES
from ritmelli.kernel import Outcome, Result, State
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.ports.sound_device.effects import (
    DeviceListChanged,
    DevicesFailed,
    OpenDevices,
)

OPEN = DevicesState(active_mic="Mic", active_headphones="Phones", list_read=True)
MOVED = DeviceListChanged(("Mic",), ("Buds",), "Mic", "Buds")
REFUSED = DevicesFailed(OpenDevices("Gone", None, lane="devices.choose_mic"), "gone")
CHOOSING = DevicesState(list_reopens=1, choosing="devices.choose_mic")
CROSSED = DevicesState(list_reopens=1, choosing="devices.choose_headphones")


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
