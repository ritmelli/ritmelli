from dataclasses import replace

from ritmelli.audio.effects import DeckHandedOver
from ritmelli.features.autoplay.state import SimilarAsked
from ritmelli.features.playback.ops.filled import filled
from ritmelli.features.playback.ops.handed import handed
from ritmelli.features.playback.ops.positioned import positioned
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.follow import follow
from ritmelli.features.queue.ops.retire import retire
from ritmelli.features.queue.ops.take import take_entry
from ritmelli.features.queue.ops.track_of import track_of
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.transition.state import Armed, TransitionState
from ritmelli.kernel import Outcome, Result, State, on


@on(DeckHandedOver)
def deck_handed_over(state: State, event: DeckHandedOver, /) -> Outcome[Result]:
    match state[TransitionState].armed, positioned(state):
        case Armed(entry=entry, plan=plan) as armed, Track() if (
            entry.qid == event.of.qid
        ):
            pass
        case _:
            return Outcome(state)
    if taken := take_entry(state, entry.qid):
        left, queued = taken
        video = video_of(state, queued.ref, queued.video)
        if video == video_of(state, entry.ref, entry.video):
            state, entry = left, filled(queued, entry)
            armed = Armed(entry, plan)
    track = track_of(state, entry)
    state, _ = retire(state)
    state = follow(state, track, similar=entry.similar)
    played = handed(state, track, event.frame, event.seconds, event.of.tag)
    overlap = TransitionState(done=plan, stage="overlap", armed=armed)
    asked = SimilarAsked(new_track=True, track=track.ref, video=event.of.tag)
    return replace(
        played,
        state=played.state.put(overlap),
        events=(*played.events, asked),
    )
