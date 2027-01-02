from ritmelli.features.devices.ops.answer_waiting import answer_waiting
from ritmelli.features.devices.ops.default_mic import first_physical
from ritmelli.features.devices.ops.wanted import DEFAULT, wanted
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.devices.tuning import LIST_TRIES
from ritmelli.kernel import Outcome, Result, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.ports.sound_device.tuning import WATCH_S


def no_mic(state: State, /) -> bool:
    """The list has no microphone to open. A virtual cable is one only when chosen."""
    physical = first_physical(*state[DevicesState].inputs)
    return physical is None and wanted(state).mic == DEFAULT


def opened_alone(state: State, /) -> Outcome[Result]:
    """No check of a filter comes after headphones that opened with no microphone. One
    that the list has is tried again."""
    if no_mic(state) or state[DevicesState].list_reopens >= LIST_TRIES:
        return answer_waiting(state, finished=True)
    return Outcome(state, effects=(Wait(WATCH_S, lane="devices.again"),))
