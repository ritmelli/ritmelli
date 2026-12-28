"""Seek: the track on the deck plays from another second of it, cut just before its
end. Paused, it stays paused; ended, it plays again. While the track loads, the deck
keeps that second; once the load went to the sound, it seeks right away. With nothing
on the deck, seek refuses.
See the POST /api/seek in `server.py:2189-2195` of `v0.7.0` and
`engine.py:3483-3490` of `v0.7.0`.
"""

from dataclasses import dataclass, replace

from ritmelli.audio.effects import SeekDeck
from ritmelli.features.playback.ops.clamped import clamped
from ritmelli.features.playback.state import Anchor, PlaybackState
from ritmelli.features.transition.ops.cancel_preparation import cancel_preparation
from ritmelli.kernel import Command, Outcome, Rejected, Result, Role, State, command


@command(roles={Role.PC, Role.PHONE}, example={"seconds": 30.0})
@dataclass(frozen=True)
class Seek(Command):
    """seconds is where it plays from, from 0 up to its length."""

    seconds: float

    def apply(self, state: State, /) -> Outcome[Result]:
        deck = state[PlaybackState]
        track = deck.track
        if track is None:
            return Outcome(state, rejected=Rejected("playback.nothing_on_deck"))
        seconds = clamped(self.seconds, track.duration)
        if deck.starting:
            seek = (SeekDeck(seconds),) if deck.load_sent else ()
            state = state.put(replace(deck, anchor=Anchor(0, seconds)))
            return Outcome(*cancel_preparation(state, *seek))
        status = "playing" if deck.status == "ended" else deck.status
        seek = SeekDeck(seconds)
        state = state.put(replace(deck, status=status))
        return Outcome(*cancel_preparation(state, seek))
