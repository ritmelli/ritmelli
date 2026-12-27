from ritmelli.features.queue.ops.as_stream import as_stream
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.ops.find_next import find_as
from ritmelli.features.transition.ops.given_up import given_up
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.storage.effects import AudioMissing


@on(AudioMissing)
def audio_missing(state: State, event: AudioMissing, /) -> Outcome[Result]:
    gone, transition = f"shelf:{event.of.record}", state[TransitionState]
    if transition.burst == "changed":
        return given_up(state, "finding")
    match state[QueueState].items:
        case (Entry(transition.qid, ref) as head, *_) if (
            ref == gone and transition.stage == "finding"
        ):
            if streamed := as_stream(state, head):
                return find_as(state, streamed)
            return given_up(state, "finding")
        case _:
            if transition.burst:
                return given_up(state, "finding")
            return Outcome(state)
