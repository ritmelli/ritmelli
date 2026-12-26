from dataclasses import replace

from ritmelli.audio.effects import FilterReaderLost
from ritmelli.features.devices.ops.reader_turns import reader_turns
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.devices.tuning import READER_LOST_S
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.clock.effects import Wait


@on(FilterReaderLost)
def filter_reader_lost(state: State, _event: FilterReaderLost, /) -> Outcome[Result]:
    turns = reader_turns(state)
    lost = replace(state[DevicesState], reader_lost=True, reader_reopens=turns)
    wait = Wait(READER_LOST_S, lane="devices.reader")
    return Outcome(state.put(lost), effects=() if turns else (wait,))
