from dataclasses import replace

from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.play_failed import play_failed
from ritmelli.features.queue.state import SkipExpired
from ritmelli.kernel import Outcome, Rejected, Result, State, on


@on(SkipExpired)
def skip_expired(state: State, _event: SkipExpired, /) -> Outcome[Result]:
    expired = state.put(replace(state[PlaybackState], backup=()))
    failed = play_failed(expired, "queue.play_failed", detail="stream timed out")
    return replace(failed, rejected=Rejected("kernel.timeout"))
