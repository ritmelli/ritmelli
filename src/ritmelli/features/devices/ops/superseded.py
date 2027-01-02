from ritmelli.features.devices.ops.track_open import OPENING
from ritmelli.features.devices.state import DevicesState
from ritmelli.ports.sound_device.effects import OpenDevices


def superseded(devices: DevicesState, reply: OpenDevices, /) -> bool:
    """Opens without a lane reply in order, so one still on its way once `track_open`
    took this reply is newer."""
    return reply.lane is None and OPENING in devices.mics_waiting
