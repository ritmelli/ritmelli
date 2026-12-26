from dataclasses import replace

from ritmelli.features.devices.ops.default_mic import default_mic
from ritmelli.features.devices.ops.left import left
from ritmelli.features.devices.ops.wanted import wanted
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.devices.tuning import READER_AGAIN_S, READER_REOPENS
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.clock.effects import Wait, Waited


@on(Waited)
def waited(state: State, event: Waited, /) -> Outcome[Result]:
    if event.of.lane == "devices.reader":
        return _lost_reader_waited(state)
    devices = state[DevicesState]
    in_use = devices.active_mic
    looks = event.of.lane == "devices.again" and default_mic(devices) is not None
    if in_use is not None and not (looks and left(devices, in_use)):
        return Outcome(state)
    tried = replace(devices, list_reopens=devices.list_reopens + 1)
    again = replace(wanted(state), lane="devices.retry")
    return Outcome(state.put(tried), effects=(again,))


def _lost_reader_waited(state: State, /) -> Outcome[Result]:
    devices = state[DevicesState]
    count_stands = devices.reader_lost
    if not count_stands:
        return Outcome(state)
    counted = replace(devices, reader_reopens=devices.reader_reopens + 1)
    asked = replace(wanted(state), lane="devices.reader_reopen")
    headphones_play_with_no_mic = (
        not devices.inputs and devices.active_headphones in devices.outputs
    )
    reopen = () if headphones_play_with_no_mic else (asked,)
    if counted.reader_reopens >= READER_REOPENS:
        return Outcome(state.put(counted), effects=reopen)
    again = Wait(READER_AGAIN_S, lane="devices.reader")
    return Outcome(state.put(counted), effects=(*reopen, again))
