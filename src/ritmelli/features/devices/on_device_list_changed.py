from dataclasses import asdict, replace

from ritmelli.features.devices.ops.wanted import DEFAULT, wanted
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.sound_device.effects import DeviceListChanged

CABLE = "cable"


def _default_mic(devices: DevicesState, /) -> str | None:
    names = (devices.default_input, *devices.inputs)
    return next((name for name in names if name and CABLE not in name.lower()), None)


@on(DeviceListChanged)
def device_list_changed(state: State, event: DeviceListChanged, /) -> Outcome[Result]:
    before = state[DevicesState]
    listed = replace(before, **asdict(event), list_read=True)
    asked = wanted(state.put(listed))
    mic_moved = _default_mic(listed) not in (None, _default_mic(before))
    moved = (asked.mic == DEFAULT and mic_moved) or (
        asked.headphones == DEFAULT and event.default_output != before.default_output
    )
    if not event.inputs or (
        asked == wanted(state) and (not before.list_read or not moved)
    ):
        return Outcome(state.put(listed))
    counted = replace(listed, reader_lost=False, reader_reopens=0, list_reopens=1)
    return Outcome(state.put(counted), effects=(asked,))
