from ritmelli.features.devices.ops.default_mic import first_physical
from ritmelli.features.devices.ops.track_open import open_on_its_way
from ritmelli.features.devices.ops.wanted import DEFAULT, wanted
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import State
from ritmelli.ports.sound_device.effects import OpenDevices


def headphones_unopened(state: State, /) -> bool:
    """The default headphones are wanted and Windows lists them, and none is open."""
    devices = state[DevicesState]
    if devices.active_headphones is not None or wanted(state).headphones != DEFAULT:
        return False
    return first_physical(devices.default_output) in devices.outputs


def opens_without_headphones(state: State, asked: OpenDevices, /) -> bool:
    """The microphone was asked alone because the default headphones are unopened."""
    return asked.headphones is None and headphones_unopened(state)


def headphones_due(state: State, /) -> bool:
    """No open on its way can still bring the headphones that are unopened."""
    return headphones_unopened(state) and not open_on_its_way(state[DevicesState])
