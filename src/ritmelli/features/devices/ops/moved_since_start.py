from ritmelli.features.devices.ops.default_mic import default_mic, first_physical
from ritmelli.features.devices.ops.wanted import DEFAULT
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import State
from ritmelli.ports.sound_device.effects import OpenDevices


def moved_since_start(state: State, asked: OpenDevices, /) -> bool:
    devices = state[DevicesState]
    mic, headphones = devices.active_mic, devices.active_headphones
    if asked.mic == DEFAULT:
        mic = default_mic(devices)
    if asked.headphones == DEFAULT:
        headphones = first_physical(devices.default_output)
    closed = devices.active_mic is None and devices.active_headphones is None
    if closed or (mic is None and devices.active_mic is not None):
        return False
    return (mic, headphones) != (devices.active_mic, devices.active_headphones)
