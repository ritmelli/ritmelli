from ritmelli.features.autoplay.ops.left_out import left_out
from ritmelli.features.autoplay.ops.songs import held_songs, songs
from ritmelli.features.autoplay.ops.swap import swapped
from ritmelli.features.autoplay.ops.tempo_of import tempo_of
from ritmelli.features.autoplay.ops.with_album_tracks import with_album_tracks
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.autoplay.tuning import NEXT_HOUR
from ritmelli.features.queue.ops.from_youtube import from_youtube
from ritmelli.features.queue.state import Entry
from ritmelli.kernel import State


def _listed(state: State, /) -> list[tuple[str, Entry]]:
    autoplay = state[AutoplayState]
    known = {each.ref: each.track for each in autoplay.looked_up}
    listed: list[tuple[str, Entry]] = []
    for each in autoplay.found:
        hit = each.hit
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
            from_youtube=from_youtube(hit.ref),
        )
        listed.append((hit.ref, swapped(state, entry, known.get(hit.ref))))
    return listed


def places(state: State, /) -> dict[str, int]:
    backwards = [*enumerate(_listed(state))][::-1]
    return {ref: at for at, (video, entry) in backwards for ref in (video, entry.ref)}


def left_to_add(state: State, /) -> list[Entry]:
    out, held, free = left_out(state), held_songs(state), list[Entry]()
    out = with_album_tracks(state, out)
    for video, entry in _listed(state):
        keys = songs(entry)
        if not {video, entry.ref} & out and held.isdisjoint(keys):
            free.append(entry)
            held.update(keys)
        out |= {video, entry.ref}
    return free


def next_hour(state: State, block: tuple[Entry, ...], room: int, /) -> list[Entry]:
    place, free = places(state), left_to_add(state)
    pool = sorted([*block, *free], key=lambda each: place.get(each.ref, -1))
    taken, total = list[Entry](), 0.0
    for each in pool:
        if len(taken) >= room and total >= NEXT_HOUR:
            break
        taken.append(each)
        total += each.duration or 0.0
    return taken
