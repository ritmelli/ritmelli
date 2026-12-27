from dataclasses import replace

from ritmelli.audio.effects import DeckHandedOver
from ritmelli.features.autoplay.state import SimilarAsked
from ritmelli.features.playback.ops.handed import handed
from ritmelli.features.playback.ops.positioned import positioned
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.follow import follow
from ritmelli.features.queue.ops.retire import retire
from ritmelli.features.queue.ops.take import take
from ritmelli.features.queue.ops.track_of import track_of
from ritmelli.features.transition.ops.passed_during import passed_during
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
    state, track = take(state, entry.qid) or (state, track_of(state, entry))
    state, _ = retire(state)
    state = follow(state, track, similar=entry.similar)
    played = handed(state, track, event.frame, event.seconds, event.of.tag)
    passed = passed_during(state, track, True)
    overlap = TransitionState(done=plan, stage="overlap", armed=armed, passed=passed)
    asked = SimilarAsked(new_track=True, track=track.ref, video=event.of.tag)
    return replace(
        played,
        state=played.state.put(overlap),
        events=(*played.events, asked),
    )
