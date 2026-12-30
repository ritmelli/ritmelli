from ritmelli.audio.effects import TransitionFailed
from ritmelli.features.queue.ops.retire import VIDEO_KEY
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.ops.given_up import given_up
from ritmelli.kernel import Outcome, Result, State, on


@on(TransitionFailed)
def transition_failed(state: State, event: TransitionFailed, /) -> Outcome[Result]:
    load, items = event.of.load, state[QueueState].items
    dropped = load.streaming and event.reason == "short_start"
    videos = filter(VIDEO_KEY.fullmatch, (first.ref for first in items[:1]))
    swapped = any(video != load.tag for video in videos)
    return given_up(state, "planning", again=dropped and not swapped)
