from ritmelli.features.devices.ops.wanted import wanted
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import State
from ritmelli.ports.clock.effects import Wait
from ritmelli.ports.sound_device.effects import OpenDevices
from ritmelli.ports.sound_device.tuning import WATCH_S


def wanted_after_setup(state: State, /) -> OpenDevices | Wait:
    if state[DevicesState].choosing is None:
        return wanted(state)
    return Wait(WATCH_S, lane="devices.mic_setup")
