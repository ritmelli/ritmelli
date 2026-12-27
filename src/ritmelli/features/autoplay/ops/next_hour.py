from ritmelli.features.autoplay.ops.known_songs import known_songs
from ritmelli.features.autoplay.ops.left_out import left_out
from ritmelli.features.autoplay.ops.songs import held_songs, songs
from ritmelli.features.autoplay.ops.swap import swapped
from ritmelli.features.autoplay.ops.tempo_of import tempo_of
from ritmelli.features.autoplay.ops.with_album_tracks import with_album_tracks
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.autoplay.tuning import NEXT_HOUR
from ritmelli.features.library.state import LibraryState
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State


def places(state: State, /) -> dict[str, int]:
    backwards = [*enumerate(state[AutoplayState].found)][::-1]
    return {
        ref: at
        for at, each in backwards
        for ref in with_album_tracks(state, {each.hit.ref})
    }


def left_to_add(state: State, /) -> list[Entry]:
    autoplay = state[AutoplayState]
    known = {each.ref: each.track for each in autoplay.looked_up}
    protected = known_songs(state)
    saved = {f"youtube:{each.youtube_id}" for each in state[LibraryState].shelf}
    out, held, free = left_out(state), held_songs(state), list[Entry]()
    queued = {video_of(state, each.ref) for each in state[QueueState].items}
    for video in (protected & out) | (queued & saved):
        if album := known.get(video):
            held.update(songs(album))
    out = with_album_tracks(state, out)
    for each in autoplay.found:
        hit = each.hit
        refs = with_album_tracks(state, {hit.ref})
        excluded = not out.isdisjoint(refs)
        out |= refs
        if excluded:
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
        track = known.get(hit.ref)
        if track and hit.ref in protected:
            keys = songs(entry) + songs(track)
        else:
            entry = swapped(state, entry, track)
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
