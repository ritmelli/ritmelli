from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.ops.played import played
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State


def known_songs(state: State, /, *, for_lookup: bool = False) -> set[str]:
    kinds = {each.hit.ref: each.kind for each in state[AutoplayState].found}
    songs = {ref for ref, kind in kinds.items() if kind == "song"}
    if not for_lookup:
        mix = (ref for ref, kind in kinds.items() if kind is None)
        songs.update(ref for ref in mix if played(state, ref))
    for each in state[QueueState].items:
        video = video_of(state, each.ref)
        saved = each.ref != video and each.kind is None and video not in kinds
        if each.similar and (each.kind == "song" or saved):
            songs.add(video)
    return songs
