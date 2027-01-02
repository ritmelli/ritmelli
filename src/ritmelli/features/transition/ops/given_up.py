from dataclasses import replace

from ritmelli.features.autoplay.ops.ask_album_tracks import ask_album_tracks
from ritmelli.features.autoplay.ops.order_by_tempo import order_by_tempo
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State
from ritmelli.ports.clock.effects import Wait


def given_up(
    state: State, stage: str, /, waits: tuple[Wait, ...] = ()
) -> Outcome[Result]:
    transition = state[TransitionState]
    if transition.stage != stage:
        return Outcome(state)
    left = order_by_tempo(state.put(replace(transition, stage="due", qid=None)))
    first = [each.qid for each in left.state[QueueState].items[:1]]
    again = waits if first == [transition.qid] else ()
    events = (*left.events, *ask_album_tracks(left))
    return Outcome(left.state, effects=again, events=events)
