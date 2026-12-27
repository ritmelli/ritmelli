from dataclasses import replace

from ritmelli.features.devices.ops.headphones_unopened import headphones_unopened
from ritmelli.features.devices.ops.is_listed import is_listed
from ritmelli.features.devices.ops.moved_since_start import moved_since_start
from ritmelli.features.devices.ops.reader_turns import reader_turns
from ritmelli.features.devices.ops.unopened import unopened
from ritmelli.features.devices.ops.wanted import DEFAULT, wanted
from ritmelli.features.devices.ops.warned import warned
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.ops.errored import errored
from ritmelli.kernel import Effect, Outcome, Result, State, message, on
from ritmelli.ports.sound_device.effects import DevicesOpened, OpenDevices
from ritmelli.storage.effects import SaveSettings


def _kept(
    wish: str | None, said: str | None, opened: str | None, here: bool, /
) -> str | None:
    return opened if here and DEFAULT == wish != said else wish


def _again(state: State, asked: OpenDevices, /) -> tuple[OpenDevices, ...]:
    devices = state[DevicesState]
    setup_ended, same_list = devices.list_reopens < 0, devices.list_reopens > 0
    if not devices.inputs and not setup_ended:
        return ()
    mic, headphones = devices.active_mic, devices.active_headphones
    mic_here = same_list or is_listed(mic, devices.inputs)
    headphones_here = same_list or is_listed(headphones, devices.outputs)
    mic_said = DEFAULT if asked.lane == "devices.choose_headphones" else asked.mic
    said = DEFAULT if asked.lane == "devices.choose_mic" else asked.headphones
    kept = wanted(state)
    kept = replace(
        kept,
        mic=_kept(kept.mic, mic_said, mic, mic_here),
        headphones=_kept(kept.headphones, said, headphones, headphones_here),
    )
    mics, outputs = [DEFAULT, mic], [DEFAULT, headphones]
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
        again = _again(state.put(chosen), asked)
        chosen = replace(chosen, choosing=None, list_reopens=len(again))
    return Outcome(
        warned(state.put(chosen), event.mic, event.headphones),
        effects=saved + (again or _headphones_again(state.put(chosen))),
    )


def _headphones_again(state: State, /) -> tuple[Effect, ...]:
    return unopened(state).effects if headphones_unopened(state) else ()
