from dataclasses import replace

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.ops.analysis_due import analysis_due
from ritmelli.features.library.ops.listened import listened
from ritmelli.features.library.ops.tuning import RETRY
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Effect, Outcome, Result, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.storage.effects import FindAudio


def analysis_if_due(
    state: State, record: Record, effects: tuple[Effect, ...], /
) -> Outcome[Result]:
    library = state[LibraryState]
    if not (analysis_due(state, record) and library.analyzing is None):
        return Outcome(state, effects=effects)
    asked = state.put(replace(library, analyzing=record.id))
    return Outcome(asked, effects=(*effects, ask_or_wait(asked, record.id)))


def deck_analysis_if_due(
    state: State, effects: tuple[Effect, ...], /
) -> Outcome[Result]:
    on_deck = listened(state)
    if on_deck is None:
        return Outcome(state, effects=effects)
    return analysis_if_due(state, on_deck, effects)


def ask_or_wait(state: State, record: str, /) -> Effect:
    busy = (
        state[AutoplayState].analyzing is not None
        or state[TransitionState].stage == "planning"
    )
    if busy:
        return Wait(RETRY, lane="library.analyze")
    return FindAudio(record, lane="library.analyze")
