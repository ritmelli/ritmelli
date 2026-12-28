from dataclasses import replace

from ritmelli.audio.effects import DeckHandedOver
from ritmelli.features.autoplay.ops.tempo_of import tempo_of
from ritmelli.features.autoplay.state import SimilarAsked
from ritmelli.features.playback.ops.handed import handed
from ritmelli.features.playback.ops.positioned import positioned
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.follow import follow
from ritmelli.features.queue.ops.retire import retire
from ritmelli.features.queue.ops.take import take
from ritmelli.features.queue.ops.track_of import track_of
from ritmelli.features.queue.ops.video_id import LINK_REFS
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
    state, track = take(state, entry.qid) or (state, None)
    if track is None or track.ref != entry.ref:
        track = track_of(state, entry)
    if (ref := entry.job or entry.ref).startswith(LINK_REFS):
        track = replace(track, ref=ref)
        if tag := event.of.tag:
            video = tag.removeprefix("youtube:")
            track = replace(track, video=video, tempo=tempo_of(state, tag))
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
