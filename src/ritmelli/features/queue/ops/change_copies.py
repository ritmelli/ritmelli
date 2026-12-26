from collections.abc import Callable, Mapping
from dataclasses import replace

from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import State


def change_copies(
    state: State, changes: Callable[[Entry | Track], Mapping[str, object]], /
) -> State:
    def changed[T: (Entry, Track)](each: T) -> T:
        return replace(each, **changes(each))

    queue, deck = state[QueueState], state[PlaybackState]
    transition = state[TransitionState]
    items = tuple(map(changed, queue.items))
    history = tuple(map(changed, queue.history))
    track = None if deck.track is None else changed(deck.track)
    on_arm = transition.armed
    armed = None if on_arm is None else replace(on_arm, entry=changed(on_arm.entry))
    for part in (
        replace(queue, items=items, history=history),
        replace(deck, track=track),
        replace(transition, armed=armed),
    ):
        if part != state[type(part)]:
            state = state.put(part)
    return state
