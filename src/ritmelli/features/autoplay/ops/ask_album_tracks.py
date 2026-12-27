from dataclasses import replace

from ritmelli.features.autoplay.ops.known_songs import known_songs
from ritmelli.features.autoplay.ops.unmeasured import hour_ahead
from ritmelli.features.autoplay.state import AlbumTracksAsked, AutoplayState
from ritmelli.features.autoplay.tuning import ALBUM_LOOKUPS_AT_ONCE
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Outcome, Result, State
from ritmelli.sources.effects import FindAlbumTrack, Similar


def wanted_lookups(state: State, /) -> set[str]:
    if not state[AutoplayState].on:
        return set()
    items = state[QueueState].items
    queued = {video_of(state, each.ref) for each in items if each.similar}
    wanted = queued | {each.ref for each in hour_ahead(state)}
    return wanted - known_songs(state, for_lookup=True)


def next_album_lookups(state: State, /) -> Outcome[Result]:
    autoplay = state[AutoplayState]
    room = int(ALBUM_LOOKUPS_AT_ONCE) - len(autoplay.looking_up)
    done = {*(e.ref for e in autoplay.looked_up), *autoplay.looking_up}
    need = wanted_lookups(state) - done - {e.hit.ref for e in autoplay.failed_lookups}
    by_ref: dict[str, Similar] = {}
    for each in autoplay.found:
        if each.hit.ref in need:
            by_ref.setdefault(each.hit.ref, each)
    if not (hits := [*by_ref.values()][:room]):
        return Outcome(state)
    asked = tuple(FindAlbumTrack(each.hit, each.kind) for each in hits)
    looking = (*autoplay.looking_up, *(each.hit.ref for each in hits))
    return Outcome(state.put(replace(autoplay, looking_up=looking)), effects=asked)


def ask_album_tracks(ordered: Outcome[Result], /) -> tuple[AlbumTracksAsked, ...]:
    return (AlbumTracksAsked(ordered.effects),) if ordered.effects else ()
