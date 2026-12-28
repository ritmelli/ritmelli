from dataclasses import replace

from ritmelli.features.devices.state import DevicesState

OPENING = "\0"
CHECKING = "\0\0"


def track_open(devices: DevicesState, *, answered: bool = False) -> DevicesState:
    """The devices rail answers each open without a lane in order."""
    waiting = devices.mics_waiting
    if not answered:
        return replace(devices, mics_waiting=(OPENING, *waiting))
    return replace(devices, mics_waiting=(*waiting[1:], CHECKING) if waiting else ())
