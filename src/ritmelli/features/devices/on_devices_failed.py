from dataclasses import replace

from ritmelli.features.devices.ops.headphones_unopened import headphones_unopened
from ritmelli.features.devices.ops.unopened import unopened
from ritmelli.features.devices.ops.wanted import wanted
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.ops.errored import errored
from ritmelli.kernel import Outcome, Rejected, Result, State, message, on
from ritmelli.ports.sound_device.effects import DevicesFailed


@on(DevicesFailed)
def devices_failed(state: State, event: DevicesFailed, /) -> Outcome[Result]:
    said = message(__name__, "devices.unopened", detail=event.reason)
    if event.of.lane == "devices.reader_reopen":
        return Outcome(errored(unopened(state).state, said))
    devices = replace(state[DevicesState], reader_lost=False, reader_reopens=0)
    if event.of.lane == devices.choosing:
        devices = replace(devices, choosing=None)
    closed = unopened(state.put(devices))
    mic_can_come_back = devices.active_mic in devices.inputs and not devices.choosing
    match event.of.lane:
        case "devices.choose" | "devices.choose_mic" | "devices.choose_headphones":
            refused = Rejected("devices.not_opened", detail=event.reason)
            return Outcome(closed.state, effects=(wanted(state),), rejected=refused)
        case _ if mic_can_come_back and headphones_unopened(state):
            return Outcome(closed.state, effects=(replace(event.of, headphones=None),))
        case _:
            return Outcome(errored(closed.state, said), closed.effects)
