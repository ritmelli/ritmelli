from dataclasses import replace

from ritmelli.features.library.ops.analysis_if_due import deck_analysis_if_due
from ritmelli.features.library.ops.in_use import in_use
from ritmelli.features.library.ops.played import played
from ritmelli.features.library.ops.tuning import FAILED_AGAIN_AFTER
from ritmelli.features.library.ops.undo_over import file_waits
from ritmelli.features.library.state import LibraryState
from ritmelli.kernel import Outcome, Result, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.storage.effects import DeleteAudio


def analysis_ended(state: State, record: str, /) -> Outcome[Result]:
    library = state[LibraryState]
    analyzed = (*library.analyzed, record)
    ended = state.put(replace(library, analyzed=analyzed, analyzing=None))
    ref = f"shelf:{record}"
    kept = file_waits(state, record) or played(ended, ref) is not None
    gone = () if kept else (DeleteAudio(record, in_use(ended, ref)),)
    return deck_analysis_if_due(ended, gone)


def failed_analysis_ended(state: State, record: str, /) -> Outcome[Result]:
    ended = analysis_ended(state, record)
    again = Wait(FAILED_AGAIN_AFTER, lane=f"library.failed:{record}")
    return replace(ended, effects=(*ended.effects, again))
