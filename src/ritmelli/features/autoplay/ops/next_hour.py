from ritmelli.features.autoplay.ops.left_out import known_songs, left_out
from ritmelli.features.autoplay.ops.songs import album_songs, held_songs, songs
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
    state: State, known: dict[str, AlbumTrack | None], out: set[str], /
) -> list[tuple[str, Entry]]:
    autoplay = state[AutoplayState]
    listed: list[tuple[str, Entry]] = []
    for each in autoplay.found:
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
    saved = {f"youtube:{each.youtube_id}" for each in state[LibraryState].shelf}
    out, held, free = left_out(state), held_songs(state), list[Entry]()
    queued = {video_of(state, each.ref) for each in state[QueueState].items}
    for video in (protected & out) | (queued & saved):
        held.update(album_songs(matches(known, video).values()))
    for video, entry in _listed(state, known, linked(known, out)):
        if video in protected:
            keys = songs(entry) + album_songs(matches(known, video).values())
        else:
            entry = swapped(state, entry, known.get(video))
            keys = songs(entry)
        if held.isdisjoint(keys):
            free.append(entry)
            held.update(keys)
    return free


def next_hour(state: State, block: tuple[Entry, ...], room: int, /) -> list[Entry]:
    place, free = places(state), left_to_add(state)
    pool = [*block, *free]
    pool.sort(key=lambda each: place.get(video_of(state, each.ref), -1))
    taken, total = list[Entry](), 0.0
    for each in pool:
        if len(taken) >= room and total >= NEXT_HOUR:
            break
        taken.append(each)
        total += each.duration or 0.0
    return taken
