from dataclasses import replace

from ritmelli.features.autoplay.ops.unanswered import unanswered
from ritmelli.features.autoplay.ops.unmeasured import unmeasured
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.ops.played import played
from ritmelli.features.library.ops.tuning import RETRY
from ritmelli.features.library.state import AnalysisAsked, LibraryState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.sources.effects import Resolve


def ask_tempo(state: State, /) -> Outcome[Result]:
    autoplay = state[AutoplayState]
    skipped = unanswered(state)
    pending = unmeasured(state).items()
    picked = ((each, seconds) for each, seconds in pending if each not in skipped)
    ref, duration = next(picked, (None, None))
    idle = state.put(replace(autoplay, analyzing=None, analyzing_duration=None))
    deck = state[PlaybackState]
    if not (autoplay.on and autoplay.settled and ref and deck.track) or deck.starting:
        return Outcome(idle)
    library, transition = state[LibraryState], state[TransitionState]
    again = (Wait(RETRY, lane="autoplay.tempo"),)
    if library.analyzing is not None or transition.stage == "planning":
        return Outcome(idle, effects=again)
    record = played(state, ref)
    if record is not None:
        return Outcome(idle, effects=again, events=(AnalysisAsked(record),))
    asked = state.put(replace(autoplay, analyzing=ref, analyzing_duration=duration))
    return Outcome(asked, effects=(Resolve(ref, lane="autoplay.tempo"),))
