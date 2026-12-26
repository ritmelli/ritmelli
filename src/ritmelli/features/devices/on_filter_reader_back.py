from dataclasses import replace

from ritmelli.audio.effects import FilterReaderBack
from ritmelli.features.devices.ops.reader_turns import reader_turns
from ritmelli.features.devices.state import DevicesState
from ritmelli.kernel import Outcome, Result, State, on


@on(FilterReaderBack)
def filter_reader_back(state: State, _event: FilterReaderBack, /) -> Outcome[Result]:
    turns = reader_turns(state)
    back = replace(state[DevicesState], reader_lost=False, reader_reopens=turns)
    return Outcome(state.put(back))
