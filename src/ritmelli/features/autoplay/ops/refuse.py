from dataclasses import replace

from ritmelli.features.autoplay.ops.songs import leave_out_songs
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.ops.video_left import video_left
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import Entry
from ritmelli.kernel import State


def refuse(state: State, entries: tuple[Entry, ...], /) -> State:
    autoplay = state[AutoplayState]
    left = (video_left(state, entry.ref) for entry in entries if entry.similar)
    similar = [video_of(state, ref) for ref in left]
    refused = tuple(dict.fromkeys((*autoplay.refused, *similar)))
    return state.put(replace(autoplay, refused=refused))


def refuse_with_songs(state: State, entries: tuple[Entry, ...], /) -> State:
    similar = [entry for entry in entries if entry.similar]
    return leave_out_songs(refuse(state, entries), similar)
