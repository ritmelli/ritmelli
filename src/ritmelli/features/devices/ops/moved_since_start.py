from ritmelli.features.devices.ops.wanted import DEFAULT, wanted
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import State

CABLE = "cable"


def moved_since_start(state: State, /) -> bool:
    devices, asked = state[DevicesState], wanted(state)
    mic, headphones = devices.active_mic, devices.active_headphones
    if asked.mic == DEFAULT:
        mic = _first_physical(devices.default_input, *devices.inputs)
    if asked.headphones == DEFAULT:
        headphones = _first_physical(devices.default_output)
    if mic is None or devices.active_mic is None:
        return False
    return (mic, headphones) != (devices.active_mic, devices.active_headphones)


def _first_physical(*names: str | None) -> str | None:
    named = (name for name in names if name is not None)
    return next((name for name in named if CABLE not in name.lower()), None)
