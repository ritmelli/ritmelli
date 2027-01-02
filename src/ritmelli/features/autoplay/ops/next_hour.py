from ritmelli.features.autoplay.ops.left_out import known_songs, left_out
from ritmelli.features.autoplay.ops.songs import (
    by_artist,
    held_items,
    held_songs,
    held_video,
    song_keys,
)
from ritmelli.features.autoplay.ops.swap import swapped
from ritmelli.features.autoplay.ops.tempo_of import tempo_of
from ritmelli.features.autoplay.ops.with_album_tracks import linked, lookups, matches
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.autoplay.tuning import NEXT_HOUR
from ritmelli.features.library.state import LibraryState
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State
from ritmelli.sources.effects import AlbumTrack


def _listed(
    state: State, known: dict[str, AlbumTrack | None], out: set[str], mix: set[str], /
) -> list[tuple[str, Entry]]:
    autoplay = state[AutoplayState]
    listed: list[tuple[str, Entry]] = []
    for each in sorted(autoplay.found, key=lambda row: row.hit.ref not in mix):
        hit = each.hit
        refs = linked(known, {hit.ref})
        available = out.isdisjoint(refs)
        out.update(refs)
        if not available:
            continue
        entry = Entry(
            "",
            hit.ref,
            hit.title,
            hit.duration,
            hit.channel,
            hit.thumb,
            similar=True,
            kind=each.kind,
            tempo=tempo_of(state, hit.ref),
            seed_title=autoplay.seed_title,
        )
        listed.append((hit.ref, entry))
    return listed


def places(state: State, /) -> dict[str, int]:
    known = lookups(state)
    backwards = [*enumerate(state[AutoplayState].found)][::-1]
    return {ref: at for at, row in backwards for ref in linked(known, {row.hit.ref})}


def left_to_add(state: State, /) -> list[Entry]:
    known, protected = lookups(state), known_songs(state)
    out, held, free = left_out(state), held_songs(state), list[Entry]()
    saved = {f"youtube:{each.youtube_id}" for each in state[LibraryState].shelf}
    queued = {video_of(state, each.ref) for each in state[QueueState].items}
    for video in (protected & out) | (queued & saved):
        held.update(song_keys(matches(known, video).values()))
    here = linked(known, {held_video(state, each) for each in held_items(state)})
    named = by_artist(each for each in known.values() if each and each.ref in here)
    mix = {r.hit.ref for r in state[AutoplayState].found if r.kind is None}
    for video, entry in _listed(state, known, linked(known, out), mix & protected):
        if video not in protected:
            entry = swapped(state, entry, known.get(video))
        rows = matches(known, entry.ref).values()
        keys = song_keys(rows, entry)
        if held.isdisjoint(keys) and named.isdisjoint(by_artist(rows, entry)):
            free.append(entry)
            held.update(keys)
    return free


def next_hour(state: State, block: tuple[Entry, ...], room: int, /) -> list[Entry]:
    place, free = places(state), left_to_add(state)
    pool = sorted([*block, *free], key=lambda e: place.get(video_of(state, e.ref), -1))
    taken, total = list[Entry](), 0.0
    for each in pool:
        if len(taken) >= room and total >= NEXT_HOUR:
            break
        taken.append(each)
        total += each.duration or 0.0
    return taken
