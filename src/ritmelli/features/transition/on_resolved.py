from ritmelli.features.queue.ops.another_song import another_song
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.ops.given_up import given_up
from ritmelli.features.transition.ops.prepare import prepare
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import Resolved


@on(Resolved)
def resolved(state: State, event: Resolved, /) -> Outcome[Result]:
    items = state[QueueState].items
    saved = items[0].ref if items and items[0].ref.startswith("shelf:") else None
    if saved and another_song(saved, event):
        return given_up(state, "finding")
    return prepare(state, saved or event.of.ref, event)
