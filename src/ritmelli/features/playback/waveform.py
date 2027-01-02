"""Waveform: the low, mid and high bands of a track, for the DJ visor of the pc and of
the phone.
A shelf record uses its file. Other tracks use the columns kept during playback,
completed from the temporary file once the deck has it in full.
The reply holds the columns in base64, and a track with no
waveform is refused, as `server.py:1978-1985` of `v0.7.0`. No request drops another one,
from any page: requests of one track that wait at the same time share one drawing."""

from dataclasses import dataclass
from typing import Literal

from ritmelli.audio.effects import AwaitWaveform, DrawWaveform
from ritmelli.features.playback.on_waveform_drawn import Columns
from ritmelli.features.playback.ops.waveform_key import waveform_key
from ritmelli.kernel import Command, Constant, Outcome, Role, State, command
from ritmelli.storage.effects import FindAudio


@command(roles={Role.PC, Role.PHONE}, example={"ref": "shelf:r1"})
@dataclass(frozen=True)
class Waveform(Command):
    """ref names the track as the deck and the queue name it: shelf:<id> for a record of
    the shelf, or the ref of a source.
    layout is the layout of the visor that asks, and chooses nothing."""

    TIMEOUT = Constant(
        300.0,
        "s",
        why="The file of a one-hour mix took up to 104 s to read, and a screen that"
        " asks while it is read for the other one waits for a second reading.",
    )

    ref: str
    layout: Literal["desk", "phone"] = "desk"

    def apply(self, state: State, /) -> Outcome[Columns]:
        record = self.ref.removeprefix("shelf:")
        if record != self.ref:
            find = FindAudio(record)
            wait = AwaitWaveform(find, self.TIMEOUT)
            return Outcome(state, effects=(wait,), reply_on=find)
        key = waveform_key(state, self.ref)
        drawing = DrawWaveform(key, kept=True, wait=self.TIMEOUT)
        return Outcome(state, reply_on=drawing)
