"""How each track left the deck by itself, for the watch: an end or a handover. The
state cannot show them: with a next track, the reaction to either already puts it on
the deck, as a skip does."""

from collections import deque
from functools import wraps
from typing import Any, NamedTuple

from ritmelli import diagnostics
from ritmelli.audio.effects import DeckEnded, DeckHandedOver, Plan
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.near_end import near_end
from ritmelli.features.transition.state import Armed, TransitionState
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


class DeckHandover(NamedTuple):
    """The same for a track that left in a handover, which gives no end, and the second
    its audio was read to."""

    state: State
    seconds: float
    read: float


_unseen = deque[DeckEnd | DeckHandover](maxlen=int(UNSEEN))


def heard(registry: Registry, /) -> Registry:
    """The same registry, which also keeps each end and each handover that counts. The
    kernel drops an end that comes after a skip or a stop, and the reaction to a
    handover that comes after one gives the state back as it was: neither is kept. Nor
    is a handover whose plan does not say what was read."""
    end, handover = ("queue", DeckEnded), ("transition", DeckHandedOver)
    on_end, on_handover = registry.reactions[end], registry.reactions[handover]

    @wraps(on_end)
    def ended(state: State, event: DeckEnded, /) -> Outcome[Any]:
        _unseen.append(DeckEnd(state, event.seconds))
        return on_end(state, event)

    @wraps(on_handover)
    def handed_over(state: State, event: DeckHandedOver, /) -> Outcome[Any]:
        outcome = on_handover(state, event)
        match state[TransitionState].armed:
            case Armed(plan=Plan(file_end=float() as read)) if (
                outcome.state is not state
            ):
                _unseen.append(DeckHandover(state, event.out_seconds, read))
            case _:
                pass
        return outcome

    kept = {end: ended, handover: handed_over}
    return registry._replace(reactions={**registry.reactions, **kept})


def taken() -> DeckEnd | DeckHandover | None:
    """The oldest one not taken yet. When a track got to its end and the app still
    looked for the next one, it leaves a reason: no rule tells it, since nothing is
    wrong with that track."""
    if not _unseen:
        return None
    end = _unseen.popleft()
    track, stage = end.state[PlaybackState].track, end.state[TransitionState].stage
    late = isinstance(end, DeckEnd) and stage == "finding"
    if late and track is not None and near_end(end.seconds, track.duration):
        diagnostics.reason("transition.next_too_late")
    return end
