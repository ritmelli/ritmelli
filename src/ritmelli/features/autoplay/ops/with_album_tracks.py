from collections.abc import Set

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.kernel import State


def with_album_tracks(state: State, videos: Set[str], /) -> set[str]:
    rows = state[AutoplayState].looked_up
    return {*videos, *(r.track.ref for r in rows if r.track and r.ref in videos)}
