"""Skip: the first entry of the queue goes on the deck, and the track that leaves the
deck goes to the end of the history. The reply waits for the deck to start and gives
the track that plays. Two skips in a row skip two entries. With an empty queue, the deck
stops as with stop, and the reply says it stopped. With autoplay on, it asks for the
similar tracks, and the first one that comes plays by itself, unless a stop, a pause,
autoplay off or another track comes before it. A track that has not started yet goes on
loading with autoplay on, and the reply says it did not stop: the queue may be empty
only until autoplay fills it again, and a second skip at the same time would stop the
music. With an empty queue and nothing on the deck, skip refuses, but not while the
similar tracks it waits for are on their way. Once the app is closing, skip refuses.
In the wait for the internet, a track that has not started yet stops too.
"""

from dataclasses import dataclass, replace

from ritmelli.features.autoplay.state import AutoplayState, SimilarAsked
from ritmelli.features.playback.ops.started import NowPlaying
from ritmelli.features.playback.ops.stopped import stopped
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.as_record import as_record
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
        deck, queue = state[PlaybackState], state[QueueState]
        autoplay = state[AutoplayState]
        if deck.track is None:
            if queue.stopped_empty and autoplay.asking_similar:
                return Outcome(state, result=Stopped(stopped=True))
            return Outcome(state, rejected=Rejected("queue.empty"))
        waits, loads = queue.waiting, as_record(state, deck.track)
        dropped = waits and (
            waits.tries
            or as_record(state, waits.track).ref != loads.ref
            or waits.track.similar != loads.similar
        )
        never_started = deck.starting and not (queue.retrying or dropped)
        if never_started and autoplay.on:
            return Outcome(state, result=Stopped(stopped=False))
        state, read = retire(state)
        state, effects = stopped(state)
        asked = (SimilarAsked(),) if autoplay.on else ()
        return Outcome(
            state.put(replace(state[QueueState], stopped_empty=autoplay.on)),
            effects=(*read, *effects),
            events=(DeckChanged(moved=True), *asked),
            result=Stopped(stopped=True),
        )
