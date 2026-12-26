from ritmelli.features.devices.ops.default_mic import default_mic, first_physical
from ritmelli.features.devices.ops.wanted import DEFAULT, is_one_of, wanted
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import State


def moved_since_start(state: State, /) -> bool:
    devices, asked = state[DevicesState], wanted(state)
    mic, headphones = devices.active_mic, devices.active_headphones
    if asked.mic == DEFAULT and not is_one_of(mic, devices.default_input):
        mic = default_mic(devices)
    default = devices.default_output
    if asked.headphones == DEFAULT and not is_one_of(headphones, default):
        headphones = first_physical(default)
    if mic is None or devices.active_mic is None or not devices.inputs:
        return False
    return (mic, headphones) != (devices.active_mic, devices.active_headphones)
