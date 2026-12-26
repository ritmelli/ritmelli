from ritmelli.features.devices.state import DevicesState
from ritmelli.health.rule import Look, Wrong, rule
from ritmelli.kernel import Constant

UNREAD_S = Constant(
    90.0,
    "s",
    why="The app opens the sound again 10, 40 and 70 s after the filter stops reading.",
)


def _unread(now: Look, /) -> DevicesState | None:
    """The devices, when no filter reads and the microphone in use should have one.
    `silent_checked` says that some microphone was ready, not which one. So one that the
    app had to set up after another one read, such as a virtual cable, may have none."""
    devices, meter = now.state[DevicesState], now.meter
    mic = devices.active_mic
    if mic is None or meter.readers or not devices.silent_checked:
        return None
    another_read = meter.headroom_min_ms is not None and not devices.reader_lost
    return None if another_read and mic in devices.mic_setup_for else devices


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
