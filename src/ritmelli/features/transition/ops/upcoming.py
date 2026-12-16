from ritmelli.features.playback.ops.positioned import positioned
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import State
from ritmelli.sources.effects import PrepareAudio


def upcoming(state: State, /) -> tuple[PrepareAudio, ...]:
    if state[TransitionState].stage != "waiting":
        return ()
    track, items = positioned(state), state[QueueState].items
    if track is None or not items:
        return ()
    head = items[0]
    if not head.similar or not head.ref.startswith("youtube:"):
        return ()
    return (PrepareAudio(head.ref, track.ref),)
