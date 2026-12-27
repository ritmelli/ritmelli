from dataclasses import replace

from ritmelli.features.devices.state import DevicesState


def mic_ready(devices: DevicesState, mic: str, /) -> DevicesState:
    ready = mic.lower()
    waiting = tuple(name for name in devices.mics_waiting if name.lower() != ready)
    return replace(devices, silent_checked=True, mics_waiting=waiting)
