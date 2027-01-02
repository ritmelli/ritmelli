from dataclasses import replace

from ritmelli.features.devices.ops.answer_waiting import answer_waiting
from ritmelli.features.devices.ops.headphones_unopened import (
    headphones_due,
    opens_without_headphones,
)
from ritmelli.features.devices.ops.no_mic import no_mic
from ritmelli.features.devices.ops.superseded import superseded
from ritmelli.features.devices.ops.track_open import track_open
from ritmelli.features.devices.ops.unopened import unopened
from ritmelli.features.devices.ops.wanted import DEFAULT, wanted
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.devices.tuning import LIST_TRIES, READER_REOPENS
from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Message, Outcome, Rejected, Result, State, message, on
from ritmelli.ports.sound_device.effects import DevicesFailed, OpenDevices


def _said(event: DevicesFailed, /) -> Message:
    return message(__name__, "devices.unopened", detail=event.reason)


def _mic_opens_alone(state: State, refused: OpenDevices, /) -> bool:
    devices = state[DevicesState]
    if devices.choosing is not None or no_mic(state):
        return False
    was_alone = devices.active_mic is not None and devices.active_headphones is None
    if refused.lane == "devices.reader_reopen" and not was_alone:
        return False
    return refused.headphones == DEFAULT and headphones_due(unopened(state).state)


def _without_the_devices_in_use(closed: State, /) -> State:
    error = closed[PlaybackState].error
    names_one = error is not None and error.key.startswith("devices.missing_")
    return errored(closed, None) if names_one else closed


@on(DevicesFailed)
def devices_failed(state: State, event: DevicesFailed, /) -> Outcome[Result]:
    state = state.put(track_open(state[DevicesState], event.of))
    if _mic_opens_alone(state, event.of):
        alone = track_open(unopened(state).state[DevicesState])
        if event.of.lane is None:
            alone = replace(alone, reader_lost=False, reader_reopens=0)
        return Outcome(state.put(alone), effects=(OpenDevices(event.of.mic, None),))
    if event.of.lane == "devices.reader_reopen":
        failed = errored(unopened(state).state, _said(event))
        devices = failed[DevicesState]
        retry = devices.reader_lost and devices.reader_reopens < READER_REOPENS
        return answer_waiting(failed, finished=not retry)
    devices = state[DevicesState]
    if not opens_without_headphones(state, event.of):
        devices = replace(devices, reader_lost=False, reader_reopens=0)
    if devices.choosing is not None and event.of.lane == devices.choosing:
        devices = replace(track_open(devices), choosing=None, list_reopens=0)
    closed = unopened(state.put(devices))
    match event.of.lane:
        case "devices.choose" | "devices.choose_mic" | "devices.choose_headphones":
            refused = Rejected("devices.not_opened", detail=event.reason)
            back = () if devices.choosing else (wanted(state),)
            return Outcome(closed.state, effects=back, rejected=refused)
        case _:
            if superseded(devices, event.of):
                told = _without_the_devices_in_use(closed.state)
            else:
                told = errored(closed.state, _said(event))
            if devices.list_reopens >= LIST_TRIES:
                return answer_waiting(told, finished=True)
            return Outcome(told, closed.effects)
