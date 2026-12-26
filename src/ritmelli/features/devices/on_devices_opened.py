from dataclasses import replace

from ritmelli.features.devices.ops.moved_since_start import moved_since_start
from ritmelli.features.devices.ops.wanted import wanted
from ritmelli.features.devices.ops.warned import warned
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.sound_device.effects import DevicesOpened, OpenDevices
from ritmelli.storage.effects import SaveSettings


@on(DevicesOpened)
def devices_opened(state: State, event: DevicesOpened, /) -> Outcome[Result]:
    devices = state[DevicesState]
    opened = replace(devices, active_mic=event.mic, active_headphones=event.headphones)
    asked = event.of
    if asked.lane != "devices.reader_reopen":
        opened = replace(opened, reader_lost=False, reader_reopens=0)
    mic, headphones = asked.mic, asked.headphones or ""
    if asked.lane == "devices.choose_mic":
        headphones = devices.chosen_headphones
    elif asked.lane == "devices.choose_headphones":
        mic = devices.chosen_mic
    elif asked.lane != "devices.choose":
        return Outcome(warned(state.put(opened), event.mic, event.headphones))
    chosen = replace(opened, chosen_mic=mic, chosen_headphones=headphones)
    saved = (
        SaveSettings("devices.chosen_mic", mic),
        SaveSettings("devices.chosen_headphones", headphones),
    )
    again: tuple[OpenDevices, ...] = ()
    if asked.lane == devices.choosing:
        chosen = replace(chosen, choosing=None, list_reopens=0)
        kept = wanted(state.put(chosen))
        given = OpenDevices(event.mic, event.headphones)
        left_out_is_back = kept not in (replace(asked, lane=None), given)
        listed_since = devices.list_reopens == 0 and devices.inputs
        if listed_since and (left_out_is_back or moved_since_start(state.put(chosen))):
            chosen = replace(chosen, list_reopens=1)
            again = (kept,)
    return Outcome(
        warned(state.put(chosen), event.mic, event.headphones),
        effects=saved + again,
    )
