from collections.abc import Callable, Mapping
from dataclasses import replace

from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.edit_history import TryingSimilar
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import State


def change_copies(
    state: State, changes: Callable[[Entry | Track], Mapping[str, object]], /
) -> State:
    def changed[T: (Entry, Track)](each: T) -> T:
        return replace(each, **changes(each))

    queue, deck = state[QueueState], state[PlaybackState]
    if isinstance(queue.waiting, TryingSimilar):
        return queue.waiting.edited(state, lambda s: change_copies(s, changes))
    transition = state[TransitionState]
    items = tuple(map(changed, queue.items))
    history = tuple(map(changed, queue.history))
    track = None if deck.track is None else changed(deck.track)
    on_arm = transition.armed
    armed = None if on_arm is None else replace(on_arm, entry=changed(on_arm.entry))
    if waits := queue.waiting:
        waits = replace(waits, entry=waits.entry and changed(waits.entry))
        queue = replace(queue, waiting=replace(waits, track=changed(waits.track)))
    return (
        state.put(replace(queue, items=items, history=history))
        .put(replace(deck, track=track))
        .put(replace(transition, armed=armed))
    )
