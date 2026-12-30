from dataclasses import replace

from ritmelli.features.autoplay.ops import songs
from ritmelli.features.autoplay.ops.left_out import known_songs, left_out
from ritmelli.features.autoplay.ops.tempo_of import tempo_of
from ritmelli.features.autoplay.ops.with_album_tracks import linked, lookups, matches
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.playback.state import PlaybackState, Track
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
    song = {track.ref, *albums}
    keys = songs.song_keys((track, *albums.values()))
    names = set(keys)

    def same(item: Entry | Track, ref: str, /) -> bool:
        rows = matches(known, ref)
        heard = songs.song_keys(rows.values(), item)
        return bool(song & {ref, *rows} or names.intersection(heard))

    deck = state[PlaybackState].track
    playing = deck and same(deck, video_of(state, deck.ref, deck.video))
    heard = video in queue.played or playing
    if video in refused or heard:
        state = songs.remember_songs(state, keys)
    queued = [
        (e, video_of(state, e.ref, None if e.similar else e.video)) for e in queue.items
    ]
    entry = next((e for e, ref in queued if e.similar and ref == video), None)
    protected = known_songs(state)
    related = {e: ref for e, ref in queued if same(e, ref)}
    saved = (e for e, ref in related.items() if ref in protected)
    keep = entry if video in protected else next(saved, None)
    excluded = names.intersection(state[AutoplayState].left_out_songs)
    if heard or excluded:
        restored = (e for e, ref in related.items() if e.ref != ref)
        keep = next((e for e in restored if excluded & set(songs.songs(e))), None)
    blocked = song & refused or any(e.pinned or not e.similar for e in related)

    def drop(copies: set[Entry]) -> State:
        duplicates = {e.qid for e in copies if e.similar and not e.pinned}
        items = tuple(e for e in queue.items if e.qid not in duplicates)
        order = tuple(qid for qid in queue.built_order if qid not in duplicates)
        return state.put(replace(queue, items=items, built_order=order))

    if entry and entry.pinned and video not in protected:
        state = drop(set(related))
        queue = state[QueueState]
    elif blocked or heard or excluded or keep:
        return drop({e for e in related if blocked or e is not keep})
    out = left_out(state)
    if song & linked(known, out - {video, track.ref}):
        return drop({e for e, ref in queued if ref == video})
    if track.ref in out:
        return state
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
