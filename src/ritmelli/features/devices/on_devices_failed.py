from dataclasses import replace

from ritmelli.features.devices.ops.answer_waiting import answer_waiting
from ritmelli.features.devices.ops.track_open import track_open
from ritmelli.features.devices.ops.unopened import unopened
from ritmelli.features.devices.ops.wanted import wanted
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.devices.tuning import LIST_TRIES
from ritmelli.features.playback.ops.errored import errored
from ritmelli.kernel import Outcome, Rejected, Result, State, message, on
from ritmelli.ports.sound_device.effects import DevicesFailed


@on(DevicesFailed)
def devices_failed(state: State, event: DevicesFailed, /) -> Outcome[Result]:
    said = message(__name__, "devices.unopened", detail=event.reason)
    if event.of.lane == "devices.reader_reopen":
        return Outcome(errored(unopened(state).state, said))
    devices = replace(state[DevicesState], reader_lost=False, reader_reopens=0)
    if event.of.lane is None:
        devices = track_open(devices, answered=True)
    if devices.choosing is not None and event.of.lane == devices.choosing:
        devices = replace(track_open(devices), choosing=None, list_reopens=0)
    closed = unopened(state.put(devices))
    match event.of.lane:
        case "devices.choose" | "devices.choose_mic" | "devices.choose_headphones":
            refused = Rejected("devices.not_opened", detail=event.reason)
            back = () if devices.choosing else (wanted(state),)
            return Outcome(closed.state, effects=back, rejected=refused)
        case _ if devices.list_reopens >= LIST_TRIES:
            return answer_waiting(errored(closed.state, said), finished=True)
        case _:
            return Outcome(errored(closed.state, said), closed.effects)
