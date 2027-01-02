from ritmelli.features.devices.ops.answer_waiting import answer_waiting
from ritmelli.features.devices.ops.default_mic import first_physical
from ritmelli.features.devices.ops.track_open import OPENING
from ritmelli.features.devices.ops.wanted import DEFAULT, wanted
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.devices.tuning import LIST_TRIES
from ritmelli.kernel import Outcome, Result, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.ports.sound_device.tuning import WATCH_S


def no_mic(state: State, /) -> bool:
    """The list has no microphone to open. A virtual cable is one only when chosen."""
    inputs = state[DevicesState].inputs
    asks_default = not inputs or wanted(state).mic == DEFAULT
    return first_physical(*inputs) is None and asks_default


def opened_alone(state: State, /) -> Outcome[Result]:
    """No check of a filter comes after headphones that opened with no microphone. One
    that the list has is tried again, unless a newer open is on its way."""
    devices = state[DevicesState]
    last = OPENING in devices.mics_waiting or devices.list_reopens >= LIST_TRIES
    if no_mic(state) or last:
        return answer_waiting(state, finished=True)
    return Outcome(state, effects=(Wait(WATCH_S, lane="devices.again"),))
