from dataclasses import replace
from ntpath import basename

from ritmelli.features.library.ops.in_use import in_use
from ritmelli.features.library.ops.let_go import pending, release
from ritmelli.features.library.ops.played import played
from ritmelli.features.library.ops.tuning import RETRY
from ritmelli.features.library.state import LibraryState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.analysis.effects import AnalyzeTrack
from ritmelli.ports.clock.effects import Wait
from ritmelli.storage.effects import AudioFound


@on(AudioFound)
def audio_found(state: State, event: AudioFound, /) -> Outcome[Result]:
    if event.of.lane != "library.analyze":
        lib, key = state[LibraryState], event.of.record
        rows, ref = pending(lib), f"shelf:{key}"
        old, name = rows.get(key), basename(event.stream)
        if old and basename(old.file) in ("", name):
            if not played(state, ref):
                rows[key] = replace(old, file=event.stream)
                return Outcome(state.put(replace(lib, removed=tuple(rows.values()))))
        elif in_use(state, ref):
            return Outcome(state)
        return Outcome(state, effects=(release(event.stream),))
    if state[TransitionState].stage == "planning":
        return Outcome(state, effects=(Wait(RETRY, lane="library.analyze"),))
    analyze = AnalyzeTrack(event.of.record, event.stream, lane="library.analyze")
    return Outcome(state, effects=(analyze,))
