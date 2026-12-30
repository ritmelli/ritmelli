from dataclasses import replace

from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.ops.find_next import find_next
from ritmelli.features.transition.ops.quiet import quiet
from ritmelli.features.transition.ops.try_again import again_unless_moved, try_again
from ritmelli.features.transition.ops.upcoming import upcoming
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.clock.effects import Waited


@on(Waited)
def waited(state: State, event: Waited, /) -> Outcome[Result]:
    transition = state[TransitionState]
    if event.of == quiet():
        return _settled(state)
    due = transition.stage == "due" and transition.burst != "changed"
    waits = (*try_again(state), *again_unless_moved(state))
    if not due or event.of not in waits:
        return Outcome(state)
    if state[PlaybackState].status != "playing":
        return Outcome(state, effects=(event.of,))
    return find_next(state)


def _settled(state: State, /) -> Outcome[Result]:
    transition = state[TransitionState]
    left = state.put(replace(transition, burst=None))
    if transition.burst != "changed":
        return Outcome(left)
    first = [each.qid for each in state[QueueState].items[:1]]
    looks = transition.stage in ("due", "finding") and first != [transition.qid]
    return find_next(left) if looks else Outcome(left, effects=upcoming(left))
