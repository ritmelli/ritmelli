from collections.abc import Set
from typing import Protocol

from ritmelli.features.autoplay.ops.left_out import left_out
from ritmelli.features.autoplay.ops.songs import held_songs, songs
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.ops.tuning import NEWEST_ROWS
from ritmelli.features.library.ops.video_left import video_left
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State
from ritmelli.sources.effects import AlbumTrack


class _OfVideo(Protocol):
    @property
    def ref(self) -> str: ...


def _ref_and_songs(album: AlbumTrack, /) -> set[str]:
    return {album.ref, *songs(Track(album.ref, album.title, channel=album.artist))}


def _videos_in_use(state: State, past: Set[str], /) -> set[str]:
    autoplay, track = state[AutoplayState], state[PlaybackState].track
    listed = {each.hit.ref for each in autoplay.found}
    out = left_out(state) | held_songs(state)
    albums = {each.ref: each.track for each in autoplay.looked_up if each.track}
    of_list = {album.ref for video, album in albums.items() if video in listed}
    old_clips = past & albums.keys()
    stays_out = {clip for clip in old_clips if _ref_and_songs(albums[clip]) & out}
    held = set[str]()
    for each in (*state[QueueState].items, *((track,) if track else ())):
        ref = video_left(state, each.ref)
        held |= {video_of(state, ref), video_of(state, ref, each.video)}
    return listed | of_list | stays_out | held


def rows_to_keep[Row: _OfVideo](
    state: State, rows: tuple[Row, ...], new: Row, also: Set[str] = frozenset(), /
) -> tuple[Row, ...]:
    newest = int(NEWEST_ROWS)
    kept = (*(each for each in rows if each.ref != new.ref), new)
    past, last = kept[:-newest], kept[-newest:]
    in_use = _videos_in_use(state, {each.ref for each in past}) | also
    return (*(each for each in past if each.ref in in_use), *last)
