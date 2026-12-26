"""Skip: the first entry of the queue goes on the deck, and the track that leaves the
deck goes to the end of the history. The reply waits for the deck to start and gives
the track that plays. Two skips in a row skip two entries. With an empty queue, the deck
stops as with stop, and the reply says it stopped. With an empty queue and nothing on
the deck, or once the app is closing, skip refuses.
"""

from dataclasses import dataclass

from ritmelli.features.playback.ops.started import NowPlaying
from ritmelli.features.playback.ops.stopped import stopped
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.retire import retire
from ritmelli.features.queue.ops.went_ahead import went_ahead
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import (
    Command,
    Constant,
    Outcome,
    Rejected,
    Result,
    Role,
    State,
    command,
)


@dataclass(frozen=True)
class Stopped(Result):
    stopped: bool


@command(roles={Role.PC, Role.PHONE, Role.REMOTE}, example={})
@dataclass(frozen=True)
class Skip(Command):
    TIMEOUT = Constant(20.0, "s", why="Resolving a stream tries three times.")

    def apply(self, state: State, /) -> Outcome[NowPlaying | Stopped]:
        played = went_ahead(state)
        if played is not None:
            return played
        if state[PlaybackState].track is None:
            return Outcome(state, rejected=Rejected("queue.empty"))
        state, read = retire(state)
        state, effects = stopped(state)
        return Outcome(
            state,
            effects=(*read, *effects),
            events=(DeckChanged(moved=True),),
            result=Stopped(stopped=True),
        )
