"""Stop: the record leaves the deck for the history, and a record of the shelf that
plays, or is paused after it started, keeps the second it stopped at. Repeat turns off,
the error clears, the quick sounds go silent, and the wait of autoplay to try the next
track ends. As `server.py:2184-2187` of `v0.7.0`."""

from dataclasses import dataclass

from ritmelli.features.playback.ops.stopped import stopped
from ritmelli.features.queue.ops.retire import retire
from ritmelli.features.transition.ops.cancel_preparation import cancel_preparation
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Command, Outcome, Result, Role, State, command


@command(roles={Role.PC, Role.PHONE}, example={})
@dataclass(frozen=True)
class Stop(Command):
    def apply(self, state: State, /) -> Outcome[Result]:
        state, read = retire(state)
        state, effects = stopped(state)
        changed = (DeckChanged(moved=True),)
        return Outcome(*cancel_preparation(state, *read, *effects), events=changed)
