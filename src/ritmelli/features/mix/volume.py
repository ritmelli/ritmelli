"""Music volume: an absolute level, or one step up or down.
One rule for every caller."""

from dataclasses import dataclass, replace
from typing import Literal

from ritmelli.audio.effects import SetMusicGain
from ritmelli.features.mix.state import MixState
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
from ritmelli.storage.effects import SaveSettings

STEP = Constant(1.4, "ratio", why="About 3 dB: the smallest change people call louder.")
MIN_STEP_UP = Constant(
    0.05, "level", why="Near silence 3 dB is inaudible; a step up must be heard."
)
FLOOR = Constant(
    0.03, "level", why="A step down never lands where nobody hears. Silence is pause."
)


@dataclass(frozen=True)
class VolumeSet(Result):
    level: float


@command(roles={Role.PC, Role.PHONE, Role.REMOTE}, example={"step": "down"})
@dataclass(frozen=True)
class Volume(Command):
    """level is the volume from 0 to 1, and past either end it is that end.
    step is one step up or down from the volume now, in place of a level."""

    level: float | None = None
    step: Literal["up", "down"] | None = None

    def apply(self, state: State, /) -> Outcome[VolumeSet]:
        now = state[MixState].volume
        if self.level is not None:
            level = min(1.0, max(0.0, self.level))
        elif self.step == "up":
            level = min(1.0, max(now * STEP, now + MIN_STEP_UP))
        elif self.step == "down":
            level = min(now, max(FLOOR, now / STEP))
        else:
            return Outcome(state, rejected=Rejected("volume.needs_level_or_step"))
        return Outcome(
            state.put(replace(state[MixState], volume=level)),
            effects=(SetMusicGain(level), SaveSettings("mix.volume", level)),
            result=VolumeSet(level),
        )
