from ritmelli.features.library.ops.analysis_if_due import deck_analysis_if_due
from ritmelli.features.library.state import DeckSettled
from ritmelli.kernel import Outcome, Result, State, on


@on(DeckSettled)
def deck_settled(state: State, _event: DeckSettled, /) -> Outcome[Result]:
    return deck_analysis_if_due(state, ())
