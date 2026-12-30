from ritmelli.features.queue.ops.another_song import another_song
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.ops.given_up import given_up
from ritmelli.features.transition.ops.prepare import prepare
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import Resolved


@on(Resolved)
def resolved(state: State, event: Resolved, /) -> Outcome[Result]:
    match state[QueueState].items:
        case (Entry(ref=ref), *_) if ref.startswith("shelf:"):
            if another_song(ref, event):
                return given_up(state, "finding")
            return prepare(state, ref, event)
        case _:
            return prepare(state, event.of.ref, event)
