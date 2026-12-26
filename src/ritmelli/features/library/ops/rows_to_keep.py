from typing import Protocol

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.ops.tuning import NEWEST_ROWS
from ritmelli.features.library.ops.video_left import video_left
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State


class _OfVideo(Protocol):
    @property
    def ref(self) -> str: ...


def _videos_in_use(state: State, /) -> set[str]:
    autoplay, track = state[AutoplayState], state[PlaybackState].track
    listed = {each.hit.ref for each in autoplay.found}
    albums = {
        each.track.ref
        for each in autoplay.looked_up
        if each.track and each.ref in listed
    }
    held = set[str]()
    for each in (*state[QueueState].items, *((track,) if track else ())):
        ref = video_left(state, each.ref)
        held |= {video_of(state, ref), video_of(state, ref, each.video)}
    return listed | albums | held


def rows_to_keep[Row: _OfVideo](
    state: State, rows: tuple[Row, ...], /
) -> tuple[Row, ...]:
    newest, in_use = int(NEWEST_ROWS), _videos_in_use(state)
    older = (each for each in rows[:-newest] if each.ref in in_use)
    return (*older, *rows[-newest:])
