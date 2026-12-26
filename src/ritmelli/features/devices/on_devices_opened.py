from dataclasses import replace

from ritmelli.features.devices.ops.moved_since_start import moved_since_start
from ritmelli.features.devices.ops.wanted import DEFAULT, is_one_of, wanted
from ritmelli.features.devices.ops.warned import warned
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.sound_device.effects import DevicesOpened, OpenDevices
from ritmelli.storage.effects import SaveSettings


def _whole_name(name: str, asked: str, opened: str, listed: tuple[str, ...], /) -> str:
    known = name != asked or is_one_of(name, DEFAULT, *listed)
    return name if known else opened


def _opens_again(state: State, asked: OpenDevices, listed_since: bool, /) -> bool:
    devices, kept = state[DevicesState], wanted(state)
    if not devices.inputs:
        return False
    default_since = (
        listed_since
        or DEFAULT == devices.chosen_mic != asked.mic
        or DEFAULT == devices.chosen_headphones != asked.headphones
    )
    if default_since and moved_since_start(state):
        return True
    outputs = (DEFAULT, asked.headphones, devices.active_headphones)
    mics = (DEFAULT, asked.mic, devices.active_mic)
    return not (is_one_of(kept.mic, *mics) and is_one_of(kept.headphones, *outputs))


@on(DevicesOpened)
def devices_opened(state: State, event: DevicesOpened, /) -> Outcome[Result]:
    devices, asked = state[DevicesState], event.of
    opened = replace(devices, active_mic=event.mic, active_headphones=event.headphones)
    if asked.lane != "devices.reader_reopen":
        opened = replace(opened, reader_lost=False, reader_reopens=0)
    named = asked.headphones or ""
    mic, headphones = asked.mic, named
    if asked.lane == "devices.choose_mic":
        headphones = devices.chosen_headphones
    elif asked.lane == "devices.choose_headphones":
        mic = devices.chosen_mic
    elif asked.lane != "devices.choose":
        return Outcome(warned(state.put(opened), event.mic, event.headphones))
    mic = _whole_name(mic, asked.mic, event.mic, devices.inputs)
    whole = event.headphones or ""
    headphones = _whole_name(headphones, named, whole, devices.outputs)
    chosen = replace(opened, chosen_mic=mic, chosen_headphones=headphones)
    saved = (
        SaveSettings("devices.chosen_mic", mic),
        SaveSettings("devices.chosen_headphones", headphones),
    )
    again: tuple[OpenDevices, ...] = ()
    if asked.lane == devices.choosing:
        chosen = replace(chosen, choosing=None, list_reopens=0)
        listed_since = devices.list_reopens == 0
        if _opens_again(state.put(chosen), asked, listed_since):
            chosen = replace(chosen, list_reopens=1)
            again = (wanted(state.put(chosen)),)
    return Outcome(
        warned(state.put(chosen), event.mic, event.headphones),
        effects=saved + again,
    )
