from ritmelli.features.devices.ops.headphones_unopened import headphones_unopened
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.devices.tuning import READER_REOPENS
from ritmelli.kernel import State


def reader_turns(state: State, /) -> int:
    turns = state[DevicesState].reader_reopens
    more_to_come = turns < READER_REOPENS and headphones_unopened(state)
    return turns if more_to_come else 0
