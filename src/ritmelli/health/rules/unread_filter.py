from ritmelli.features.devices.state import DevicesState
from ritmelli.health.rule import Look, Wrong, rule
from ritmelli.kernel import Constant
from ritmelli.ports.sound_device.wasapi import CABLE

UNREAD_S = Constant(
    90.0,
    "s",
    why="The last time the app opens the sound again for a lost reader is before this.",
)


def _unread(now: Look, /) -> DevicesState | None:
    """The devices, when no filter reads and the microphone in use should have one. A
    virtual cable that the app had to set up may have none, even after a setup that ran
    to its end."""
    devices = now.state[DevicesState]
    mic = devices.active_mic
    if mic is None or now.meter.readers or not devices.silent_checked:
        return None
    cable_set_up = CABLE in mic.lower() and mic in devices.mic_setup_for
    return None if cable_set_up else devices


@rule("devices.filter_unread", after=UNREAD_S)
def unread_filter(now: Look, _before: Look, /) -> Wrong | None:
    devices = _unread(now)
    if devices is None or not now.meter.ring:
        return None
    since_opened = {
        "reopens": devices.reader_reopens,
        "read_before": devices.reader_lost,
    }
    return Wrong(devices.active_mic, since_opened)


@rule("devices.filter_absent", after=UNREAD_S)
def absent_filter(now: Look, _before: Look, /) -> Wrong | None:
    devices = _unread(now)
    if devices is None or now.meter.ring:
        return None
    mic = devices.active_mic
    return Wrong(mic, {"setup_asked": mic in devices.mic_setup_for})
