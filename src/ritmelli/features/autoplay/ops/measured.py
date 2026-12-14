from dataclasses import replace

from ritmelli.features.autoplay.ops.ask_tempo import ask_tempo
from ritmelli.features.autoplay.state import AutoplayState, VideoTempo
from ritmelli.features.library.ops.tuning import FAILED_AGAIN_AFTER
from ritmelli.features.queue.ops.spread_tempo import spread_tempo
from ritmelli.kernel import Outcome, Result, State
from ritmelli.ports.clock.effects import Wait


def measured(state: State, video: str, /) -> Outcome[Result]:
    autoplay = state[AutoplayState]
    analyzing = autoplay.analyzing or video
    analyzed = (*autoplay.analyzed, VideoTempo(analyzing, None))
    asked = ask_tempo(spread_tempo(state.put(replace(autoplay, analyzed=analyzed))))
    again = Wait(FAILED_AGAIN_AFTER, lane=f"autoplay.failed:{analyzing}")
    return replace(asked, effects=(*asked.effects, again))
