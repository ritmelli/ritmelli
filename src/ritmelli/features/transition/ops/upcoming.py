from dataclasses import replace

from ritmelli.audio.effects import MarkDeck
from ritmelli.features.playback.ops.positioned import positioned
from ritmelli.features.queue.ops.as_record import as_record
from ritmelli.features.queue.ops.video_of import ref_by_video
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State
from ritmelli.sources.effects import PrepareAudio


def upcoming(state: State, /) -> tuple[PrepareAudio, ...]:
    if state[TransitionState].stage != "waiting":
        return ()
    track, items = positioned(state), state[QueueState].items
    if track is None or not items:
        return ()
    head = as_record(state, items[0])
    if not head.similar or not head.ref.startswith("youtube:"):
        return ()
    return (PrepareAudio(head.ref, ref_by_video(track.ref, track.video)),)


def wait_for_mark(state: State, mark: float, /) -> Outcome[Result]:
    waiting = state.put(replace(state[TransitionState], stage="waiting"))
    marking = MarkDeck(mark, lane="transition.mark")
    return Outcome(waiting, effects=(marking, *upcoming(waiting)))
