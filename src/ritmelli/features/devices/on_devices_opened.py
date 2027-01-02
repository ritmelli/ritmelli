from dataclasses import replace

from ritmelli.features.devices.on_devices_failed import devices_failed
from ritmelli.features.devices.ops.headphones_unopened import (
    headphones_due,
    headphones_unopened,
)
from ritmelli.features.devices.ops.is_listed import is_listed
from ritmelli.features.devices.ops.moved_since_start import moved_since_start
from ritmelli.features.devices.ops.no_mic import no_mic, opened_alone
from ritmelli.features.devices.ops.superseded import superseded
from ritmelli.features.devices.ops.track_open import track_open
from ritmelli.features.devices.ops.unopened import unopened
from ritmelli.features.devices.ops.wanted import DEFAULT, wanted
from ritmelli.features.devices.ops.warned import warned
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.devices.tuning import LIST_TRIES
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.sound_device.effects import (
    NO_MICROPHONE,
    DevicesFailed,
    DevicesOpened,
    OpenDevices,
)
from ritmelli.storage.effects import SaveSettings


def _kept(
    wish: str | None, said: str | None, opened: str | None, here: bool, /
) -> str | None:
    return opened if here and DEFAULT == wish != said else wish


def _again(state: State, asked: OpenDevices, /) -> tuple[OpenDevices, ...]:
    devices = state[DevicesState]
    opens_again, same_list = devices.list_reopens < 0, devices.list_reopens > 0
    if not devices.inputs and not opens_again:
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
    mics, outputs = [DEFAULT], [DEFAULT, headphones]
    if same_list:
        mics, outputs = [*mics, asked.mic], [*outputs, asked.headphones]
    default_since = (
        not same_list
        or DEFAULT == devices.chosen_mic != asked.mic
        or DEFAULT == devices.chosen_headphones != asked.headphones
    )
    mic_stays = kept.mic in mics or is_listed(kept.mic, (mic,))
    stays = mic_stays and (
        kept.headphones in outputs or is_listed(kept.headphones, (headphones,))
    )
    moved = default_since and moved_since_start(state, kept)
    return () if stays and not moved and not opens_again else (kept,)


def _tried_again(state: State, /) -> Outcome[Result]:
    devices = state[DevicesState]
    if devices.active_mic is None:
        return opened_alone(state)
    due = devices.list_reopens < LIST_TRIES and headphones_due(state)
    return Outcome(state, effects=unopened(state).effects if due else ())


@on(DevicesOpened)
def devices_opened(state: State, event: DevicesOpened, /) -> Outcome[Result]:
    devices, asked = state[DevicesState], event.of
    chose_mic = asked.lane in ("devices.choose", "devices.choose_mic")
    if event.mic is None and chose_mic and not no_mic(state):
        return devices_failed(state, DevicesFailed(asked, NO_MICROPHONE))
    opened = replace(devices, active_mic=event.mic, active_headphones=event.headphones)
    refused = asked.headphones is None and headphones_unopened(state)
    counts_on = ("devices.reader_reopen", "devices.retry")
    if event.mic is not None and not refused and asked.lane not in counts_on:
        opened = replace(opened, reader_lost=False, reader_reopens=0)
    mic, headphones = asked.mic, asked.headphones or ""
    if asked.lane == "devices.choose_mic":
        headphones = devices.chosen_headphones
    elif asked.lane == "devices.choose_headphones":
        mic = devices.chosen_mic
    elif asked.lane != "devices.choose":
        opened = track_open(opened, asked)
        earlier = superseded(opened, asked)
        told = warned(
            state.put(opened),
            event.mic,
            event.headphones,
            earlier=earlier,
            refused=refused,
        )
        reader_turn = asked.lane == "devices.reader_reopen"
        if reader_turn and event.mic is not None:
            return Outcome(told)
        return _tried_again(told)
    chosen = replace(opened, chosen_mic=mic, chosen_headphones=headphones)
    saved = (
        SaveSettings("devices.chosen_mic", mic),
        SaveSettings("devices.chosen_headphones", headphones),
    )
    again: tuple[OpenDevices, ...] = ()
    if asked.lane == devices.choosing:
        again = _again(state.put(chosen), asked)
        if again:
            chosen = track_open(chosen)
        chosen = replace(chosen, choosing=None, list_reopens=len(again))
    told = warned(state.put(chosen), event.mic, event.headphones)
    done = _tried_again(told)
    return replace(done, effects=(*saved, *(again or done.effects)))
