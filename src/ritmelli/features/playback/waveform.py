"""Waveform: the low, mid and high bands of a track, for the DJ visor of the pc and of
the phone.
A shelf record uses its file. Other tracks use the columns kept during playback,
completed from the temporary file once the deck has it in full.
The reply holds the columns in base64, and a track with no
waveform is refused, as `server.py:1978-1985` of `v0.7.0`. Each layout keeps its own
lane: unlike there, a newer request of the same layout drops the one still waiting."""

from dataclasses import dataclass
from typing import Literal

from ritmelli.features.playback.on_waveform_drawn import Columns
from ritmelli.features.playback.ops.draw_waveform import draw_waveform
from ritmelli.features.playback.ops.waveform_key import waveform_key
from ritmelli.kernel import Command, Constant, Outcome, Role, State, command
from ritmelli.storage.effects import FindAudio


@command(roles={Role.PC, Role.PHONE}, example={"ref": "shelf:r1"})
@dataclass(frozen=True)
class Waveform(Command):
    """ref names the track as the deck and the queue name it: shelf:<id> for a record of
    the shelf, or the ref of a source.
    layout is the layout of the visor that asks."""

    TIMEOUT = Constant(
        300.0,
        "s",
        why="The file of a one-hour mix took up to 104 s to read, and the pc and the"
        " phone that ask at once wait in turn.",
    )

    ref: str
    layout: Literal["desk", "phone"] = "desk"

    def apply(self, state: State, /) -> Outcome[Columns]:
        lane = f"playback.waveform.{self.layout}"
        record = self.ref.removeprefix("shelf:")
        if record != self.ref:
            return Outcome(state, reply_on=FindAudio(record, lane=lane))
        return draw_waveform(state, waveform_key(state, self.ref), lane, kept=True)
