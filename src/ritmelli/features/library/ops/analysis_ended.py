from dataclasses import replace

from ritmelli.features.library.ops.analysis_if_due import deck_analysis_if_due
from ritmelli.features.library.ops.let_go import let_go
from ritmelli.features.library.ops.tuning import FAILED_AGAIN_AFTER
from ritmelli.features.library.state import LibraryState
from ritmelli.kernel import Outcome, Result, State
from ritmelli.ports.clock.effects import Wait


def analysis_ended(state: State, record: str, /) -> Outcome[Result]:
    library = state[LibraryState]
    analyzed = (*library.analyzed, record)
    ended = state.put(replace(library, analyzed=analyzed, analyzing=None))
    return deck_analysis_if_due(ended, let_go(ended, record))


def failed_analysis_ended(state: State, record: str, /) -> Outcome[Result]:
    ended = analysis_ended(state, record)
    again = Wait(FAILED_AGAIN_AFTER, lane=f"library.failed:{record}")
    return replace(ended, effects=(*ended.effects, again))
