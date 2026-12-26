from dataclasses import replace

from ritmelli.features.devices.ops.moved_since_start import moved_since_start
from ritmelli.features.devices.ops.wanted import DEFAULT, wanted
from ritmelli.features.devices.ops.warned import warned
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.sound_device.effects import DevicesOpened, OpenDevices
from ritmelli.storage.effects import SaveSettings

Name = str | None


def _kept(wish: Name, said: Name, opened: Name, here: tuple[Name, ...], /) -> Name:
    named_and_not_listed = DEFAULT == wish != said
    listed = str(opened).lower() in [str(each).lower() for each in here]
    return opened if named_and_not_listed and listed else wish


def _again(state: State, asked: OpenDevices, /) -> tuple[OpenDevices, ...]:
    devices = state[DevicesState]
    setup_ended, same_list = devices.list_reopens < 0, devices.list_reopens > 0
    if not devices.inputs and not setup_ended:
        return ()
    inputs = (devices.active_mic,) if same_list else devices.inputs
    outputs = (devices.active_headphones,) if same_list else devices.outputs
    mic_said = DEFAULT if asked.lane == "devices.choose_headphones" else asked.mic
    said = DEFAULT if asked.lane == "devices.choose_mic" else asked.headphones
    kept = wanted(state)
    kept = replace(
        kept,
        mic=_kept(kept.mic, mic_said, devices.active_mic, inputs),
        headphones=_kept(kept.headphones, said, devices.active_headphones, outputs),
    )
    mics, outputs = [DEFAULT, devices.active_mic], [DEFAULT, devices.active_headphones]
    if same_list:
        mics, outputs = [*mics, asked.mic], [*outputs, asked.headphones]
    default_since = (
        not same_list
        or DEFAULT == devices.chosen_mic != asked.mic
        or DEFAULT == devices.chosen_headphones != asked.headphones
    )
    stays = kept.mic in mics and kept.headphones in outputs
    moved = default_since and moved_since_start(state, kept)
    return () if stays and not moved and not setup_ended else (kept,)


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
