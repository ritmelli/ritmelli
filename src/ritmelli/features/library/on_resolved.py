from ritmelli.features.library.ops.analysis_ended import failed_analysis_ended
from ritmelli.features.library.ops.played import played
from ritmelli.features.library.ops.tuning import RETRY
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.as_stream import recording
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.analysis.effects import AnalyzeTrack
from ritmelli.ports.clock.effects import Wait
from ritmelli.sources.effects import Resolved


def _duration(state: State, record: Record, /) -> float | None:
    if record.duration:
        return record.duration
    entries = (state[PlaybackState].track, *state[QueueState].items)
    ours = [e for e in entries if e is not None and played(state, e.ref) == record]
    return (ours[0].duration or None) if ours else None


@on(Resolved)
def resolved(state: State, event: Resolved, /) -> Outcome[Result]:
    record = played(state, f"shelf:{state[LibraryState].analyzing}")
    if record is None or state[TransitionState].stage == "planning":
        return Outcome(state, effects=(Wait(RETRY, lane="library.analyze"),))
    if not recording(state, f"shelf:{record.id}", event):
        return failed_analysis_ended(state, record.id)
    duration = _duration(state, record) or event.duration
    analyze = AnalyzeTrack(record.id, event.stream, duration, lane="library.analyze")
    return Outcome(state, effects=(analyze,))
