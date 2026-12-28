from collections.abc import Iterable
from dataclasses import replace

from ritmelli.features.autoplay.ops.left_out import known_songs, left_out
from ritmelli.features.autoplay.ops.songs import album_songs, remember_songs, songs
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
    albums = matches(known, track.ref)
    keys = album_songs((track, *albums.values()))
    if video in refused:
        state = remember_songs(state, keys)
    excluded = set(keys).intersection(state[AutoplayState].left_out_songs)
    similar = [(e, video_of(state, e.ref)) for e in queue.items if e.similar]
    protected = known_songs(state)
    kept = {ref: e for e, ref in similar if ref in protected}
    keep = kept.get(video, kept.get(track.ref))
    song = {track.ref, *albums}
    removed = bool(song & refused or excluded)

    def drop(copies: Iterable[Entry]) -> State:
        duplicates = {e.qid for e in copies if not e.pinned}
        items = tuple(e for e in queue.items if e.qid not in duplicates)
        order = tuple(qid for qid in queue.built_order if qid not in duplicates)
        return state.put(replace(queue, items=items, built_order=order))

    if removed or keep:
        return drop(
            e
            for e, ref in similar
            if (removed or e is not keep)
            and (song & linked(known, {ref}) or excluded.intersection(songs(e)))
        )
    out = left_out(state)
    copies = [e for e, ref in similar if ref == video]
    if song & linked(known, out - {video, track.ref}):
        return drop(copies)
    if not copies or track.ref in out:
        return state
    entry = copies[0]
    items = tuple(
        swapped(state, each, track) if each is entry else each for each in queue.items
    )
    return state.put(replace(queue, items=items))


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
