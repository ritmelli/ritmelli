from ritmelli.features.autoplay.ops.known_songs import known_songs
from ritmelli.features.autoplay.ops.unmeasured import hour_ahead
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.kernel import State


def unanswered(state: State, /) -> set[str]:
    autoplay = state[AutoplayState]
    answered = known_songs(state) | {each.ref for each in autoplay.looked_up}
    answered |= {each.hit.ref for each in autoplay.failed_lookups}
    return {
        each.ref
        for each in hour_ahead(state)
        if each.kind != "song" and video_of(state, each.ref) not in answered
    }
