"""Shut the app down, as closing its window does: a record of the shelf that plays,
or is paused after it started, keeps the second it stopped at, the deck and the quick
sounds go silent, and then the window closes. Only the pc, since only the pc turns it
back on.
A deleted record can't come back after it, so its file goes unless the sound holds it.
As `server.py:2360-2372` of `v0.7.0`."""

from dataclasses import dataclass, replace

from ritmelli.audio.effects import ReadPosition
from ritmelli.features.library.ops.undo_over import undo_closed
from ritmelli.features.playback.ops.positioned import positioned
from ritmelli.features.playback.ops.stopped import stopped
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Command, Outcome, Result, Role, State, command
from ritmelli.ports.window.effects import CloseWindow


@command(roles={Role.PC}, example={})
@dataclass(frozen=True)
class Shutdown(Command):
    def apply(self, state: State, /) -> Outcome[Result]:
        closing, gone = undo_closed(state)
        closing = closing.put(replace(state[WindowState], closing=True))
        if (track := positioned(state)) is None:
            closing, silence = stopped(closing)
            return Outcome(closing, effects=(*gone, *silence, CloseWindow()))
        return Outcome(closing, effects=gone, reply_on=ReadPosition(track.ref))
