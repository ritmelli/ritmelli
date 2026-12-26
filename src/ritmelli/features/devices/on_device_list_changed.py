from dataclasses import asdict, replace

from ritmelli.features.devices.ops.default_mic import default_mic
from ritmelli.features.devices.ops.left import left
from ritmelli.features.devices.ops.moved_since_start import moved_since_start
from ritmelli.features.devices.ops.wanted import DEFAULT, wanted
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.sound_device.effects import DeviceListChanged


@on(DeviceListChanged)
def device_list_changed(state: State, event: DeviceListChanged, /) -> Outcome[Result]:
    before = state[DevicesState]
    listed = replace(before, **asdict(event), list_read=True)
    after = state.put(listed)
    if before.choosing is not None:
        return Outcome(after)
    asked = wanted(after)
    if before.list_read:
        chosen_mic_came = asked.mic not in (DEFAULT, *before.inputs)
        in_use = before.active_mic
        mic_in_use_came = in_use in event.inputs and left(before, in_use)
        mic_moved = default_mic(listed) not in (None, default_mic(before))
        moved = (
            chosen_mic_came
            or mic_in_use_came
            or (asked.mic == DEFAULT and mic_moved)
            or (
                asked.headphones == DEFAULT
                and event.default_output != before.default_output
            )
        )
    else:
        moved = moved_since_start(after)
    if not event.inputs or (asked == wanted(state) and not moved):
        return Outcome(after)
    counted = replace(listed, reader_lost=False, reader_reopens=0, list_reopens=1)
    return Outcome(state.put(counted), effects=(asked,))
