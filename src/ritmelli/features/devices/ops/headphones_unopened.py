from ritmelli.features.devices.ops.default_mic import first_physical
from ritmelli.features.devices.ops.default_output import default_output
from ritmelli.features.devices.ops.wanted import DEFAULT, wanted
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import State


def headphones_unopened(state: State, /) -> bool:
    devices = state[DevicesState]
    if devices.active_headphones is not None or wanted(state).headphones != DEFAULT:
        return False
    return first_physical(default_output(devices)) is not None
