from dataclasses import replace

from ritmelli.features.devices.state import DevicesState
from ritmelli.ports.sound_device.effects import OpenDevices

OPENING = "\0"
CHECKING = "\0\0"


def track_open(devices: DevicesState, reply: OpenDevices | None = None) -> DevicesState:
    """Opens without a lane reply in order. Only the latest retry can reply."""
    waiting = devices.mics_waiting
    if reply is None:
        return replace(devices, mics_waiting=(OPENING, *waiting))
    if reply.lane:
        marker = OPENING + reply.lane
        waiting = tuple(CHECKING if n == marker else n for n in waiting)
        return replace(devices, mics_waiting=waiting)
    return replace(devices, mics_waiting=(*waiting[1:], CHECKING))
