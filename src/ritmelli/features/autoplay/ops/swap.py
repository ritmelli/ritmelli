from dataclasses import replace

from ritmelli.features.autoplay.ops.known_songs import known_songs
from ritmelli.features.autoplay.ops.left_out import left_out
from ritmelli.features.autoplay.ops.songs import album_songs, remember_songs
from ritmelli.features.autoplay.ops.tempo_of import tempo_of
from ritmelli.features.autoplay.ops.with_album_tracks import linked, lookups, matches
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State
from ritmelli.sources.effects import AlbumTrack


def swap(state: State, video: str, track: AlbumTrack | None, /) -> State:
    queue = state[QueueState]
    if track is None:
        return state
    known = lookups(state)
    refused = linked(known, set(state[AutoplayState].refused))
    if video in refused:
        state = remember_songs(state, album_songs(matches(known, video).values()))
    similar = [(e, video_of(state, e.ref)) for e in queue.items if e.similar]
    entry = next((e for e, ref in similar if ref == video), None)
    song = linked(known, {track.ref})
    removed = bool(song & refused)
    if removed or (entry and video in known_songs(state)):
        copies = (
            e
            for e, ref in similar
            if (removed or e is not entry) and song & linked(known, {ref})
        )
    else:
        out = left_out(state)
        copies = (e for e, ref in similar if ref == video)
        if song.isdisjoint(linked(known, out - {video, track.ref})):
            if entry is None or track.ref in out:
                return state
            album = swapped(state, entry, track)
            items = tuple(album if e is entry else e for e in queue.items)
            return state.put(replace(queue, items=items))
    duplicates = {e.qid for e in copies if not e.pinned}
    items = tuple(e for e in queue.items if e.qid not in duplicates)
    order = tuple(qid for qid in queue.built_order if qid not in duplicates)
    return state.put(replace(queue, items=items, built_order=order))


def swapped(state: State, entry: Entry, track: AlbumTrack | None, /) -> Entry:
    if track is None:
        return entry
    return replace(
        entry,
        ref=track.ref,
        video=None,
        title=track.title,
        album_title=None,
        album_artist=None,
        duration=track.duration,
        channel=track.artist,
        thumb=track.cover or entry.thumb,
        kind="song",
        tempo=tempo_of(state, track.ref),
    )
