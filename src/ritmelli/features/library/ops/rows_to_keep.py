from typing import Protocol

from ritmelli.features.autoplay.ops.left_out import left_out
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.ops.tuning import NEWEST_ROWS
from ritmelli.features.library.ops.video_left import video_left
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State


class _OfVideo(Protocol):
    @property
    def ref(self) -> str: ...


def _videos_in_use(state: State, /) -> set[str]:
    autoplay, track = state[AutoplayState], state[PlaybackState].track
    listed, out = {each.hit.ref for each in autoplay.found}, left_out(state)
    albums = {each.ref: each.track.ref for each in autoplay.looked_up if each.track}
    of_list = {album for video, album in albums.items() if video in listed}
    stays_out = {video for video, album in albums.items() if album in out}
    shelf = state[LibraryState].shelf
    not_leveled = {f"youtube:{each.youtube_id}" for each in shelf if each.lufs is None}
    held = set[str]()
    for each in (*state[QueueState].items, *((track,) if track else ())):
        ref = video_left(state, each.ref)
        held |= {video_of(state, ref), video_of(state, ref, each.video)}
    return listed | of_list | stays_out | not_leveled | held


def rows_to_keep[Row: _OfVideo](
    state: State, rows: tuple[Row, ...], new: Row, /
) -> tuple[Row, ...]:
    newest, in_use = int(NEWEST_ROWS), _videos_in_use(state)
    kept = (*(each for each in rows if each.ref != new.ref), new)
    older = (each for each in kept[:-newest] if each.ref in in_use)
    return (*older, *kept[-newest:])
