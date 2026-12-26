"""Skip: the first entry of the queue goes on the deck, and the track that leaves the
deck goes to the end of the history. The reply waits for the deck to start and gives
the track that plays. Two skips in a row skip two entries. With an empty queue, the deck
stops as with stop, and the reply says it stopped. With autoplay on, though, a track
that neither started nor failed loads on, and the reply says it did not stop: the queue
may be empty only until autoplay fills it again, and a second skip at the same time
would stop the music. With an empty queue and nothing on the deck, or once the app is
closing, skip refuses.
"""

from dataclasses import dataclass

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.playback.ops.started import NowPlaying
from ritmelli.features.playback.ops.stopped import stopped
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.retire import retire
from ritmelli.features.queue.ops.went_ahead import went_ahead
from ritmelli.features.queue.state import QueueState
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
        deck = state[PlaybackState]
        if deck.track is None:
            return Outcome(state, rejected=Rejected("queue.empty"))
        queue = state[QueueState]
        failed = queue.retrying or (queue.waiting and queue.waiting.tries)
        never_started = deck.starting and not failed
        if never_started and state[AutoplayState].on:
            return Outcome(state, result=Stopped(stopped=False))
        state, read = retire(state)
        state, effects = stopped(state)
        return Outcome(
            state,
            effects=(*read, *effects),
            events=(DeckChanged(moved=True),),
            result=Stopped(stopped=True),
        )
