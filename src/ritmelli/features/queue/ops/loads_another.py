from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.as_record import as_record
from ritmelli.features.queue.state import Waiting
from ritmelli.kernel import State


def loads_another(state: State, track: Track, waiting: Waiting, /) -> bool:
    loads, held = as_record(state, track), as_record(state, waiting.track)
    return (loads.ref, loads.similar) != (held.ref, held.similar)
