from ritmelli.audio.effects import ReadPosition
from ritmelli.features.playback.ops.load import load
from ritmelli.features.queue.ops.as_record import as_record
from ritmelli.features.queue.ops.follow import follow
from ritmelli.features.queue.ops.retire import retire
from ritmelli.features.queue.ops.take import take
from ritmelli.features.queue.state import QueueState
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Rejected, State
from ritmelli.sources.effects import Resolve
from ritmelli.storage.effects import FindAudio

CLOSING = Rejected("queue.closing")


def advance(
    state: State, /, qid: str | None = None
) -> tuple[State, tuple[ReadPosition, ...], Resolve | FindAudio] | None:
    if state[WindowState].closing:
        return None
    items = state[QueueState].items
    if qid is None:
        qid = next((item.qid for item in items), "")
    taken = take(state, qid)
    if taken is None:
        return None
    state, track = taken
    track = as_record(state, track)
    state, read = retire(state)
    similar = any(item.qid == qid and item.similar for item in items)
    state = follow(state, track, similar=similar)
    state, resolve = load(state, track, 0.0, False)
    return state, read, resolve
