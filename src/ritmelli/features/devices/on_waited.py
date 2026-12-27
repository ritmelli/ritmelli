from dataclasses import replace

from ritmelli.features.devices.ops.headphones_unopened import headphones_unopened
from ritmelli.features.devices.ops.reader_turns import reader_turns
from ritmelli.features.devices.ops.wanted import wanted
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.devices.tuning import READER_AGAIN_S, READER_REOPENS
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.clock.effects import Wait, Waited


@on(Waited)
def waited(state: State, event: Waited, /) -> Outcome[Result]:
    devices = state[DevicesState]
    if devices.choosing is not None:
        return Outcome(state)
    if event.of.lane == "devices.reader":
        return _lost_reader_waited(state)
    if devices.active_mic is not None and not headphones_unopened(state):
        return Outcome(state)
    tried = replace(devices, list_reopens=devices.list_reopens + 1)
    again = replace(wanted(state), lane="devices.retry")
    return Outcome(state.put(tried), effects=(again,))


def _lost_reader_waited(state: State, /) -> Outcome[Result]:
    devices = state[DevicesState]
    count_stands = devices.reader_lost or reader_turns(state) > 0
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
