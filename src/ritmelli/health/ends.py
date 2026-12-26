"""The ends of the track on the deck, for the watch. The state cannot show them: with
a next track, the reaction to an end already puts it on the deck, as a skip does."""

from collections import deque
from functools import wraps
from typing import Any, NamedTuple

from ritmelli import diagnostics
from ritmelli.audio.effects import DeckEnded
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.near_end import near_end
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Constant, Outcome, State
from ritmelli.kernel.command import Registry

UNSEEN = Constant(
    8,
    "ends",
    why="Each one holds a whole state, and nobody takes them once the watch is gone.",
)


class DeckEnd(NamedTuple):
    """The state as the end came, its track still on the deck, and the second of it."""

    state: State
    seconds: float


_unseen = deque[DeckEnd](maxlen=int(UNSEEN))


def heard(registry: Registry, /) -> Registry:
    """The same registry, which also keeps each end that the kernel takes. The kernel
    drops an end that comes after a skip or a stop, so that one is not kept."""
    key = "queue", DeckEnded
    react = registry.reactions[key]

    @wraps(react)
    def kept(state: State, event: DeckEnded, /) -> Outcome[Any]:
        _unseen.append(DeckEnd(state, event.seconds))
        return react(state, event)

    return registry._replace(reactions={**registry.reactions, key: kept})


def taken() -> DeckEnd | None:
    """The oldest end not taken yet. When its track got to its end and the app still
    looked for the next one, it leaves a reason: no rule tells it, since nothing is
    wrong with that track."""
    if not _unseen:
        return None
    end = state, seconds = _unseen.popleft()
    track, stage = state[PlaybackState].track, state[TransitionState].stage
    if track is not None and stage == "finding" and near_end(seconds, track.duration):
        diagnostics.reason("transition.next_too_late")
    return end
