"""Play a record of the shelf, on the deck or on top of the music. The track that leaves
the deck goes to the history. A record the shelf lacks is refused. Once the app is
closing, nothing plays. As `server.py:2159-2166` of `v0.7.0`."""

from dataclasses import dataclass
from math import inf

from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.ops.record_track import record_track
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.same_refs import same_refs
from ritmelli.features.queue.state import DeckAsked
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
from ritmelli.storage.effects import FindAudio

QUICK = Constant(
    15.0,
    "s",
    why="A record up to this long plays on top of the music, and a record on top"
    " that is not in the quick sounds by hand plays up to this long, as in v0.7.0.",
)


@dataclass(frozen=True)
class Played(Result):
    on_top: bool


@command(roles={Role.PC, Role.PHONE, Role.REMOTE}, example={"id": "r1"})
@dataclass(frozen=True)
class Play(Command):
    """id is the record of the shelf.
    start is the second it plays from, up to its length.
    resume plays it from where it stopped last, when start is none; with neither, it
    plays from 0.
    repeat turns repeat on or off; none keeps it for the same record and turns it off
    for another.
    on_top is true to play it on top of the music and false for the deck; none plays a
    record of up to 15 s on top when start is none and resume is off."""

    id: str
    start: float | None = None
    resume: bool = False
    repeat: bool | None = None
    on_top: bool | None = None

    def apply(self, state: State, /) -> Outcome[Played]:
        shelf = state[LibraryState].shelf
        record = next((each for each in shelf if each.id == self.id), None)
        if record is None:
            return Outcome(state, rejected=Rejected("playback.missing"))
        ref = f"shelf:{record.id}"
        short = (record.duration or inf) <= QUICK
        on_top = short and self.start is None and not self.resume
        if self.on_top is not None:
            on_top = self.on_top
        if on_top:
            find = FindAudio(record.id, lane="quick.find")
            return Outcome(state, effects=(find,), result=Played(on_top=True))
        deck = state[PlaybackState]
        same = deck.track is not None and deck.track.ref in same_refs(state, ref)
        kept = deck.repeat if same else False
        repeat = kept if self.repeat is None else self.repeat
        resumed = record.last_position if self.resume else 0.0
        start = resumed if self.start is None else self.start
        asked = DeckAsked(record_track(state, record), start, repeat)
        return Outcome(state, events=(asked,), result=Played(on_top=False))
