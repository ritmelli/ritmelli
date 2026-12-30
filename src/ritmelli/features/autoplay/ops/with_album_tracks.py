from collections.abc import Set

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.kernel import State
from ritmelli.sources.effects import AlbumTrack


def lookups(state: State, /) -> dict[str, AlbumTrack | None]:
    return {row.ref: row.track for row in state[AutoplayState].looked_up}


def matches(known: dict[str, AlbumTrack | None], ref: str, /) -> dict[str, AlbumTrack]:
    found: dict[str, AlbumTrack] = {}
    while (track := known.get(ref)) and track.ref not in found:
        found[track.ref] = track
        ref = track.ref
    return found


def linked(known: dict[str, AlbumTrack | None], videos: Set[str], /) -> set[str]:
    return {*videos, *(ref for video in videos for ref in matches(known, video))}


def with_album_tracks(state: State, videos: Set[str], /) -> set[str]:
    return linked(lookups(state), videos)
