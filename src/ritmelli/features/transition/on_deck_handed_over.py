from dataclasses import replace

from ritmelli.audio.effects import DeckHandedOver
from ritmelli.features.autoplay.state import SimilarAsked
from ritmelli.features.playback.ops.filled import filled
from ritmelli.features.playback.ops.handed import handed
from ritmelli.features.playback.ops.positioned import positioned
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.drop_similar import drop_entries
from ritmelli.features.queue.ops.follow import follow
from ritmelli.features.queue.ops.retire import retire
from ritmelli.features.queue.ops.track_of import track_of
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import QueueState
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
    queued = next((e for e in state[QueueState].items if e.qid == entry.qid), None)
    if queued and video_of(state, queued.ref, queued.video) == video_of(
        state, entry.ref, entry.video
    ):
        state, entry = drop_entries(state, {entry.qid}), filled(queued, entry)
        armed = Armed(entry, plan)
    elif queued and queued.similar and queued.kind != "song":
        state = drop_entries(state, {entry.qid})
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
