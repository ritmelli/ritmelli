from dataclasses import replace

from ritmelli.audio.effects import PositionRead
from ritmelli.features.library.ops.stopped_at import stopped_at
from ritmelli.features.playback.ops.positioned import positioned
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.video_of import ref_by_video
from ritmelli.features.queue.ops.went_back import WentBack, went_back
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Constant, Outcome, Rejected, State, on

RESTART = Constant(
    3.0,
    "s",
    why="Past this second of the record, previous starts it over, as in v0.7.0.",
)


@on(PositionRead)
def position_read(state: State, event: PositionRead, /) -> Outcome[WentBack]:
    ref = event.of.tag.removeprefix("save:")
    if ref != event.of.tag:
        return Outcome(*stopped_at(state, ref, event.seconds))
    ref = event.of.tag.removeprefix("track:")
    track = ref != event.of.tag
    deck = state[PlaybackState]
    if deck.starting or deck.track is None or deck.track.ref != ref:
        return Outcome(state, rejected=Rejected("queue.deck_changed"))
    if track and not state[QueueState].history:
        return Outcome(state, rejected=Rejected("queue.no_previous"))
    done = went_back(state, not track and event.seconds > RESTART)
    if done.result == WentBack("start") or positioned(state) is None:
        return done
    ref = ref_by_video(ref, deck.track.video)
    swapped, save = stopped_at(done.state, ref, event.seconds)
    return replace(done, state=swapped, effects=(*save, *done.effects))
