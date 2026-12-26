from dataclasses import replace

from ritmelli.features.devices.state import DevicesState
from ritmelli.features.devices.tuning import LIST_TRIES
from ritmelli.kernel import Outcome, Result, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.ports.sound_device.tuning import WATCH_S


def unopened(state: State, /) -> Outcome[Result]:
    devices = state[DevicesState]
    closed = replace(devices, active_mic=None, active_headphones=None)
    tried = devices.list_reopens >= LIST_TRIES
    again = () if tried else (Wait(WATCH_S, lane="devices.again"),)
    return Outcome(state.put(closed), effects=again)
