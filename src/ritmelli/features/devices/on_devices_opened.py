from dataclasses import replace

from ritmelli.features.devices.ops.headphones_unopened import headphones_unopened
from ritmelli.features.devices.ops.moved_since_start import moved_since_start
from ritmelli.features.devices.ops.reader_turns import reader_turns
from ritmelli.features.devices.ops.unopened import unopened
from ritmelli.features.devices.ops.wanted import wanted
from ritmelli.features.devices.ops.warned import warned
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.ops.errored import errored
from ritmelli.kernel import Effect, Outcome, Result, State, message, on
from ritmelli.ports.sound_device.effects import DevicesOpened, OpenDevices
from ritmelli.storage.effects import SaveSettings


@on(DevicesOpened)
def devices_opened(state: State, event: DevicesOpened, /) -> Outcome[Result]:
    devices = state[DevicesState]
    opened = replace(devices, active_mic=event.mic, active_headphones=event.headphones)
    asked = event.of
    if asked.lane != "devices.reader_reopen":
        turns = reader_turns(state)
        opened = replace(opened, reader_lost=False, reader_reopens=turns)
    mic, headphones = asked.mic, asked.headphones or ""
    if asked.lane == "devices.choose_mic":
        headphones = devices.chosen_headphones
    elif asked.lane == "devices.choose_headphones":
        mic = devices.chosen_mic
    elif asked.lane != "devices.choose":
        after = state.put(opened)
        said = warned(after, event.mic, event.headphones)
        if asked.headphones is None and headphones_unopened(after):
            said = errored(after, message(__name__, "devices.unopened_headphones"))
        return Outcome(said, effects=_headphones_again(after))
    chosen = replace(opened, chosen_mic=mic, chosen_headphones=headphones)
    saved = (
        SaveSettings("devices.chosen_mic", mic),
        SaveSettings("devices.chosen_headphones", headphones),
    )
    again: tuple[OpenDevices, ...] = ()
    if asked.lane == devices.choosing:
        chosen = replace(chosen, choosing=None)
        if moved_since_start(state.put(chosen)):
            chosen = replace(chosen, list_reopens=1)
            again = (wanted(state.put(chosen)),)
    return Outcome(
        warned(state.put(chosen), event.mic, event.headphones),
        effects=saved + (again or _headphones_again(state.put(chosen))),
    )


def _headphones_again(state: State, /) -> tuple[Effect, ...]:
    return unopened(state).effects if headphones_unopened(state) else ()
