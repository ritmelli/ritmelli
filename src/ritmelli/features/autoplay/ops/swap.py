from collections.abc import Iterable
from dataclasses import replace

from ritmelli.features.autoplay.ops import songs
from ritmelli.features.autoplay.ops.left_out import known_songs, left_out
from ritmelli.features.autoplay.ops.tempo_of import tempo_of
from ritmelli.features.autoplay.ops.with_album_tracks import linked, lookups, matches
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.ops.without import without
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State
from ritmelli.sources.effects import AlbumTrack


def _loose(entries: Iterable[Entry], /) -> list[Entry]:
    return [each for each in entries if each.similar and not each.pinned]


def _without(state: State, copies: Iterable[Entry], /) -> State:
    return without(state, {each.qid for each in _loose(copies)})


def drop_same_song(state: State, track: AlbumTrack | None, /) -> State:
    if track is None:
        return state
    known = lookups(state)
    albums = {track.ref: track, **matches(known, track.ref)}
    names = songs.by_artist(albums.values())

    def same(item: Entry | Track, /) -> bool:
        rows = matches(known, video := songs.held_video(state, item))
        named = names & songs.by_artist(rows.values(), item)
        return bool(named or albums.keys() & {video, *rows})

    deck = state[PlaybackState].track
    copies = [each for each in state[QueueState].items if same(each)]
    loose = _loose(copies)
    here = (deck and same(deck)) or len(loose) < len(copies)
    first = min(loose, key=lambda each: each.ref != track.ref, default=None)
    return _without(state, [each for each in loose if here or each is not first])


def swap(state: State, video: str, track: AlbumTrack | None, /) -> State:
    queue = state[QueueState]
    if track is None:
        return state
    known = lookups(state)
    refused = linked(known, set(state[AutoplayState].refused))
    albums = matches(known, track.ref)
    song = {track.ref, *albums}
    keys = songs.song_keys((track, *albums.values()))
    deck = state[PlaybackState].track
    playing = deck and video_of(state, deck.ref, deck.video) == video
    heard = video in queue.played or playing
    if video in refused or heard:
        state = songs.remember_songs(state, keys)
    names = set(keys)
    similar = [(e, video_of(state, e.ref)) for e in queue.items if e.similar]
    entry = next((e for e, ref in similar if ref == video), None)
    protected = known_songs(state)
    candidates = ((e, ref, matches(known, ref)) for e, ref in similar)
    related = {
        e: ref
        for e, ref, rows in candidates
        if song & {ref, *rows} or names.intersection(songs.song_keys(rows.values(), e))
    }
    saved = (e for e, ref in related.items() if ref in protected)
    keep = entry if video in protected else next(saved, None)
    excluded = names.intersection(state[AutoplayState].left_out_songs)
    if heard or excluded:
        restored = (e for e, ref in related.items() if e.ref != ref)
        keep = next((e for e in restored if excluded & set(songs.songs(e))), None)
    blocked = song & refused or any(e.pinned for e in related)

    if entry and entry.pinned and video not in protected:
        state = _without(state, related)
        queue = state[QueueState]
    elif blocked or heard or excluded or keep:
        return _without(state, [e for e in related if blocked or e is not keep])
    out = left_out(state)
    if song & linked(known, out - {video, track.ref}):
        return _without(state, [e for e, ref in similar if ref == video])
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
