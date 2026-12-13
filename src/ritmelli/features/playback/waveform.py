"""Waveform: the low, mid and high bands of a track, for the DJ visor of the pc and of
the phone.
A record of the shelf is drawn from its file, and any other track from what the deck
has read of its stream. The reply holds the columns in base64, and a track with no
waveform is refused, as `server.py:1978-1985` of `v0.7.0`. Unlike there, a newer
request drops the one still waiting."""

from dataclasses import dataclass
from typing import Literal

from ritmelli.features.playback.on_waveform_drawn import Columns
from ritmelli.features.playback.ops.draw_waveform import draw_waveform
from ritmelli.features.playback.ops.waveform_key import waveform_key
from ritmelli.kernel import Command, Outcome, Role, State, command
from ritmelli.storage.effects import FindAudio


@command(roles={Role.PC, Role.PHONE}, example={"ref": "shelf:r1"})
@dataclass(frozen=True)
class Waveform(Command):
    """ref names the track as the deck and the queue name it: shelf:<id> for a record of
    the shelf, or the ref of a source.
    layout is the layout of the visor that asks."""

    ref: str
    layout: Literal["desk", "phone"] = "desk"

    def apply(self, state: State, /) -> Outcome[Columns]:
        record = self.ref.removeprefix("shelf:")
        if record != self.ref:
            return Outcome(state, reply_on=FindAudio(record, lane="playback.waveform"))
        return draw_waveform(state, waveform_key(state, self.ref), kept=True)
