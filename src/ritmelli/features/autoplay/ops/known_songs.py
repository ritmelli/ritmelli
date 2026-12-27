from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.ops.played import played
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State


def known_songs(state: State, /) -> set[str]:
    found = state[AutoplayState].found
    listed = {each.hit.ref for each in found if each.kind}
    songs = {each.hit.ref for each in found if each.kind == "song"}
    unsaid = {each.hit.ref for each in found if not each.kind}
    songs |= {video for video in unsaid if played(state, video)}
    for each in state[QueueState].items:
        video = video_of(state, each.ref)
        saved = each.ref != video and each.kind is None and video not in listed
        if each.similar and (each.kind == "song" or saved):
            songs.add(video)
    return songs
