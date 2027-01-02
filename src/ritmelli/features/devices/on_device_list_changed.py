from dataclasses import asdict, replace

from ritmelli.features.devices.ops.answer_waiting import answer_waiting
from ritmelli.features.devices.ops.default_mic import default_mic
from ritmelli.features.devices.ops.follow_output import output_moved, without_mic
from ritmelli.features.devices.ops.is_listed import is_listed
from ritmelli.features.devices.ops.moved_since_start import moved_since_start
from ritmelli.features.devices.ops.no_mic import no_mic
from ritmelli.features.devices.ops.track_open import OPENING, track_open
from ritmelli.features.devices.ops.wanted import DEFAULT, wanted
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.devices.tuning import SLOW_OPEN_S
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.clock.effects import Wait
from ritmelli.ports.sound_device.effects import DeviceListChanged


@on(DeviceListChanged)
def device_list_changed(state: State, event: DeviceListChanged, /) -> Outcome[Result]:
    before = state[DevicesState]
    listed = replace(before, **asdict(event), list_read=True)
    if before.choosing is not None:
        mic_came = before.list_read and not all(
            is_listed(each, before.inputs) for each in event.inputs
        )
        opens_again = mic_came or before.list_reopens < 0
        since_choice = -1 if opens_again and default_mic(listed) is not None else 0
        return answer_waiting(state.put(replace(listed, list_reopens=since_choice)))
    after = state.put(listed)
    asked = wanted(after)
    alone = no_mic(after) and default_mic(listed) is None
    if alone:
        moved = output_moved(state, after)
    elif before.list_read:
        named = asked.mic != DEFAULT
        chosen_mic_came = named and not is_listed(asked.mic, before.inputs)
        mic_moved = default_mic(listed) not in (None, default_mic(before))
        mic, headphones = before.active_mic, before.active_headphones
        mic_came = mic is None and no_mic(state) and OPENING not in before.mics_waiting
        mic_left = is_listed(mic, before.inputs) and mic not in event.inputs
        headphones_left = (
            is_listed(headphones, before.outputs) and headphones not in event.outputs
        )
        moved = (
            chosen_mic_came
            or mic_came
            or (default_mic(listed) is not None and (mic_left or headphones_left))
            or (asked.mic == DEFAULT and mic_moved)
            or (
                asked.headphones == DEFAULT
                and event.default_output != before.default_output
            )
        )
    else:
        moved = moved_since_start(after, asked)
    if alone and not moved:
        return answer_waiting(without_mic(after))
    stays = not event.inputs or (asked == wanted(state) and not moved)
    if stays and not alone:
        return answer_waiting(after)
    counted = replace(listed, reader_lost=False, reader_reopens=0, list_reopens=1)
    closed = before.list_read and before.active_headphones is None and no_mic(state)
    after_this_open = Wait(SLOW_OPEN_S, lane="devices.again")
    tries = (after_this_open,) if closed and before.list_reopens else ()
    return Outcome(state.put(track_open(counted)), effects=(asked, *tries))
