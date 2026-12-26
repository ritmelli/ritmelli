from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import State
from ritmelli.ports.sound_device.effects import OpenDevices

DEFAULT = "default"


def wanted(state: State, /) -> OpenDevices:
    devices = state[DevicesState]
    connected = devices.inputs + devices.outputs
    mic = devices.chosen_mic
    if connected and mic not in devices.inputs:
        mic = DEFAULT
    headphones = devices.chosen_headphones or None
    if headphones and connected and headphones not in devices.outputs:
        headphones = DEFAULT
    return OpenDevices(mic, headphones)
