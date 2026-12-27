from dataclasses import asdict, replace

from ritmelli.features.devices.ops.default_mic import default_mic
from ritmelli.features.devices.ops.default_output import default_output
from ritmelli.features.devices.ops.headphones_unopened import headphones_unopened
from ritmelli.features.devices.ops.is_listed import is_listed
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
        since_choice = min(before.list_reopens, 0)
        return Outcome(state.put(replace(listed, list_reopens=since_choice)))
    asked = wanted(after)
    if before.list_read:
        chosen_mic_came = asked.mic not in (DEFAULT, *before.inputs)
        mic_moved = default_mic(listed) not in (None, default_mic(before))
        output_came = default_output(before) is None and headphones_unopened(after)
        mic, headphones = before.active_mic, before.active_headphones
        mic_left = is_listed(mic, before.inputs) and not is_listed(mic, event.inputs)
        headphones_left = is_listed(headphones, before.outputs) and not is_listed(
            headphones, event.outputs
        )
        moved = (
            chosen_mic_came
            or output_came
            or (default_mic(listed) is not None and (mic_left or headphones_left))
            or (asked.mic == DEFAULT and mic_moved)
            or (
                asked.headphones == DEFAULT
                and event.default_output != before.default_output
            )
        )
    else:
        moved = moved_since_start(after, asked)
    if not event.inputs or (asked == wanted(state) and not moved):
        return Outcome(after)
    counted = replace(listed, reader_lost=False, reader_reopens=0, list_reopens=1)
    return Outcome(state.put(counted), effects=(asked,))
