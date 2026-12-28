from dataclasses import replace

from ritmelli.features.autoplay.ops.ask_album_tracks import ask_album_tracks
from ritmelli.features.autoplay.ops.order_by_tempo import order_by_tempo
from ritmelli.features.playback.ops.positioned import positioned
from ritmelli.features.transition.ops.drop_if_prepared import drop_if_prepared
from ritmelli.features.transition.ops.possible import possible
from ritmelli.features.transition.ops.upcoming import wait_for_mark
from ritmelli.features.transition.state import Armed, DeckChanged, TransitionState
from ritmelli.kernel import Outcome, Result, State, on


@on(DeckChanged)
def deck_changed(state: State, event: DeckChanged, /) -> Outcome[Result]:
    transition, on_air = state[TransitionState], positioned(state)
    done = None if event.moved else transition.done
    match transition:
        case TransitionState(stage="overlap", armed=Armed(entry=entry)) if (
            on_air is not None and on_air.ref == entry.ref
        ):
            return Outcome(state.put(replace(transition, done=done)))
        case _:
            pass
    drop = drop_if_prepared(state)
    off_air = transition.stage == "armed" and on_air is None
    left = TransitionState(done=done, armed=None if off_air else transition.armed)
    ordered = order_by_tempo(state.put(left))
    asked = ask_album_tracks(ordered)
    mark = possible(state)
    if mark is None:
        return Outcome(ordered.state, effects=drop, events=asked)
    ready = wait_for_mark(ordered.state, mark)
    return Outcome(ready.state, (*drop, *ready.effects), asked)
