from dataclasses import replace

from ritmelli.features.devices.ops.moved_since_start import moved_since_start
from ritmelli.features.devices.ops.wanted import (
    DEFAULT,
    is_one_of,
    wanted_after_choice,
)
from ritmelli.features.devices.ops.warned import warned
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.sound_device.effects import DevicesOpened, OpenDevices
from ritmelli.storage.effects import SaveSettings


def _again(state: State, asked: OpenDevices, /) -> tuple[OpenDevices, ...]:
    devices = state[DevicesState]
    if not devices.inputs:
        return ()
    kept, same_list = wanted_after_choice(state), devices.list_reopens > 0
    mics, outputs = [DEFAULT, devices.active_mic], [DEFAULT, devices.active_headphones]
    if same_list:
        mics, outputs = [*mics, asked.mic], [*outputs, asked.headphones]
    default_since = (
        not same_list
        or DEFAULT == devices.chosen_mic != asked.mic
        or DEFAULT == devices.chosen_headphones != asked.headphones
    )
    stays = is_one_of(kept.mic, *mics) and is_one_of(kept.headphones, *outputs)
    moved = default_since and moved_since_start(state, kept)
    return () if stays and not moved else (kept,)


@on(DevicesOpened)
def devices_opened(state: State, event: DevicesOpened, /) -> Outcome[Result]:
    devices, asked = state[DevicesState], event.of
    opened = replace(devices, active_mic=event.mic, active_headphones=event.headphones)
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
        again = _again(state.put(chosen), asked)
        chosen = replace(chosen, choosing=None, list_reopens=len(again))
    return Outcome(
        warned(state.put(chosen), event.mic, event.headphones),
        effects=saved + again,
    )
