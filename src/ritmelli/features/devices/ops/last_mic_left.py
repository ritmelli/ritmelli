from ritmelli.features.devices.ops.default_mic import default_mic
from ritmelli.features.devices.ops.wanted import DEFAULT, wanted
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import State


def last_mic_left(state: State, mic: str, /) -> bool:
    """Whether the last list tells that the microphone is gone and no other can open. A
    list with no device tells nothing, and one with no name can be this microphone."""
    devices = state[DevicesState]
    if wanted(state).mic != DEFAULT or default_mic(devices) is not None:
        return False
    listed = bool(devices.inputs or devices.outputs)
    known = (*devices.inputs, devices.default_input)
    return listed and mic not in known and "" not in known
