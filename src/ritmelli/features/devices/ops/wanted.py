from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import State
from ritmelli.ports.sound_device.effects import OpenDevices

DEFAULT = "default"


def is_one_of(name: str | None, /, *names: str | None) -> bool:
    return (name or "").lower() in [(each or "").lower() for each in names]


def wanted(state: State, /) -> OpenDevices:
    devices = state[DevicesState]
    connected = devices.inputs + devices.outputs
    mic = devices.chosen_mic
    if connected and not is_one_of(mic, *devices.inputs):
        mic = DEFAULT
    headphones = devices.chosen_headphones or None
    if headphones and connected and not is_one_of(headphones, *devices.outputs):
        headphones = DEFAULT
    return OpenDevices(mic, headphones)
