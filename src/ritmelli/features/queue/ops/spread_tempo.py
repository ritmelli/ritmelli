from collections.abc import Mapping

from ritmelli.features.autoplay.ops.tempo_of import tempo_of
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.change_copies import change_copies
from ritmelli.features.queue.state import Entry
from ritmelli.kernel import State


def spread_tempo(state: State, /) -> State:
    def tempo(each: Entry | Track) -> Mapping[str, object]:
        return {"tempo": tempo_of(state, each.ref, each.video) or each.tempo}

    return change_copies(state, tempo)
