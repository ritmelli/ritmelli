"""Shut the app down, as closing its window does: a record of the shelf that plays,
or is paused after it started, keeps the second it stopped at, the deck and the quick
sounds go silent, and then the window closes. The files of the records that a restore
could still put back go too, but for those a download or the analysis holds. Only the
pc, since only the pc turns it back on. As `server.py:2360-2372` of `v0.7.0`."""

from dataclasses import dataclass, replace

from ritmelli.audio.effects import ReadPosition
from ritmelli.features.library.ops.let_go import let_go
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.ops.positioned import positioned
from ritmelli.features.playback.ops.stopped import stopped
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Command, Outcome, Result, Role, State, command
from ritmelli.ports.window.effects import CloseWindow


@command(roles={Role.PC}, example={})
@dataclass(frozen=True)
class Shutdown(Command):
    def apply(self, state: State, /) -> Outcome[Result]:
        gone = let_go(state, state[LibraryState].removed)
        closing = gone.state.put(replace(state[WindowState], closing=True))
        if (track := positioned(state)) is None:
            closing, silence = stopped(closing)
            return Outcome(closing, effects=(*gone.effects, *silence, CloseWindow()))
        read = ReadPosition(track.ref)
        return Outcome(closing, effects=gone.effects, reply_on=read)
