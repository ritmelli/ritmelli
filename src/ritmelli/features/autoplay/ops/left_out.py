from ritmelli.features.autoplay.ops.songs import held_items
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.ops.played import played
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State


def left_out(state: State, /) -> set[str]:
    held = {video_of(state, each.ref, each.video) for each in held_items(state)}
    return {*state[AutoplayState].refused, *state[QueueState].played, *held}


def known_songs(state: State, /, *, for_lookup: bool = False) -> set[str]:
    kinds = {each.hit.ref: each.kind for each in state[AutoplayState].found}
    songs = {ref for ref, kind in kinds.items() if kind == "song"}
    for each in state[QueueState].items:
        video = video_of(state, each.ref)
        saved = each.ref != video and video not in kinds
        if each.similar and (each.kind == "song" or saved):
            songs.add(video)
        if each.pinned:
            kinds.setdefault(video, each.kind)
    if not for_lookup:
        mix = (ref for ref, kind in kinds.items() if kind is None)
        songs.update(ref for ref in mix if played(state, ref))
    return songs
