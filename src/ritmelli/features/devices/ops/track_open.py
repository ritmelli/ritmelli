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
    if lane := reply.lane:
        waiting = tuple(CHECKING if n == OPENING + lane else n for n in waiting)
        return replace(devices, mics_waiting=waiting)
    return replace(devices, mics_waiting=(*waiting[1:], CHECKING))


def open_on_its_way(devices: DevicesState, /) -> bool:
    waiting = devices.mics_waiting
    return any(n.startswith(OPENING) and n != CHECKING for n in waiting)
