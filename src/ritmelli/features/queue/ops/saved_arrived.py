from ritmelli.features.queue.state import QueueState, StreamAsked
from ritmelli.kernel import State


def saved_arrived(state: State, ref: str, /) -> tuple[StreamAsked, ...]:
    if state[QueueState].waiting is None or not ref.startswith("shelf:"):
        return ()
    return (StreamAsked(),)
