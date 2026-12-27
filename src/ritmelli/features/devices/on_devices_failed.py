from dataclasses import replace

from ritmelli.features.devices.ops.default_mic import first_physical
from ritmelli.features.devices.ops.headphones_unopened import headphones_unopened
from ritmelli.features.devices.ops.reader_turns import reader_turns
from ritmelli.features.devices.ops.unopened import unopened
from ritmelli.features.devices.ops.wanted import DEFAULT, wanted
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.playback.ops.errored import errored
from ritmelli.kernel import Outcome, Rejected, Result, State, message, on
from ritmelli.ports.sound_device.effects import DevicesFailed


@on(DevicesFailed)
def devices_failed(state: State, event: DevicesFailed, /) -> Outcome[Result]:
    devices, asked = state[DevicesState], event.of
    if asked.lane != "devices.reader_reopen":
        turns = reader_turns(state)
        devices = replace(devices, reader_lost=False, reader_reopens=turns)
    if devices.choosing is not None and asked.lane == devices.choosing:
        devices = replace(devices, choosing=None, list_reopens=0)
    closed = unopened(state.put(devices))
    mic_listed = first_physical(*devices.inputs) is not None
    mic_can_open = mic_listed and not devices.choosing
    default_refused = asked.headphones == DEFAULT and headphones_unopened(closed.state)
    match asked.lane:
        case "devices.choose" | "devices.choose_mic" | "devices.choose_headphones":
            refused = Rejected("devices.not_opened", detail=event.reason)
            back = () if devices.choosing else (wanted(state),)
            return Outcome(closed.state, effects=back, rejected=refused)
        case _ if mic_can_open and default_refused:
            return Outcome(closed.state, effects=(replace(asked, headphones=None),))
        case _:
            said = message(__name__, "devices.unopened", detail=event.reason)
            again = () if asked.lane == "devices.reader_reopen" else closed.effects
            return Outcome(errored(closed.state, said), again)
