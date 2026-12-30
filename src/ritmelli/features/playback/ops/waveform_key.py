from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.video_of import ref_by_video
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State
from ritmelli.sources.effects import Resolved
from ritmelli.storage.effects import AudioFound


def keep_waveform(found: Resolved | AudioFound) -> bool:
    if not isinstance(found, Resolved):
        return False
    return found.of.similar or found.of.stream_error is not None


def waveform_key(state: State, ref: str, /) -> str:
    deck, queue = state[PlaybackState].track, state[QueueState]
    for each in (deck, *queue.items, *reversed(queue.history)):
        if each is not None and each.ref == ref:
            key = ref_by_video(ref, each.video)
            if key != ref:
                return key
    return ref
