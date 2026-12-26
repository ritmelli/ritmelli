"""Pause the deck and silence the quick sounds on top of it. A deck that is still
loading pauses too: the track that leaves goes silent at once, and the new one starts
paused, at the second it was to start from. With nothing playing, only the quick
sounds stop. A pause also ends the wait of autoplay to try the next track, so no
music starts by itself after it. A record of the shelf keeps the second the sound
paused at. As `server.py:2169-2172` of `v0.7.0`."""

from dataclasses import dataclass

from ritmelli.features.playback.ops.paused import paused
from ritmelli.kernel import Command, Outcome, Result, Role, State, command


@command(roles={Role.PC, Role.PHONE, Role.REMOTE}, example={})
@dataclass(frozen=True)
class Pause(Command):
    def apply(self, state: State, /) -> Outcome[Result]:
        state, effects = paused(state)
        return Outcome(state, effects=effects)
