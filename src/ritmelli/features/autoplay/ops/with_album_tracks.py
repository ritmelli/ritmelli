from collections.abc import Set

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.kernel import State
from ritmelli.sources.effects import AlbumTrack


def matches(known: dict[str, AlbumTrack | None], ref: str, /) -> dict[str, AlbumTrack]:
    found: dict[str, AlbumTrack] = {}
    while (track := known.get(ref)) and track.ref not in found:
        found[track.ref] = track
        ref = track.ref
    return found


def with_album_tracks(state: State, videos: Set[str], /) -> set[str]:
    known = {row.ref: row.track for row in state[AutoplayState].looked_up}
    return {*videos, *(ref for video in videos for ref in matches(known, video))}
