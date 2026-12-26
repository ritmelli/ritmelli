"""Lower the music for a while, in the game and in the headphones, as when someone talks
over it. Nothing is saved: down in one block, the music comes back by itself when the
time ends, at 20 dB a second. A new duck replaces the one before, and zero in db or in
ms ends it.
As the POST /api/abaixa in `server.py:2255-2265` of `v0.7.0`, which came back in one
block and left the headphones as they were."""

from dataclasses import dataclass

from ritmelli.audio.effects import DuckMusic
from ritmelli.features.mix import state as mix
from ritmelli.features.mix.ops.ducked import ducked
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
from ritmelli.ports.clock.effects import Wait

DEEPEST = Constant(40.0, "dB", why="The most the music goes down, as in v0.7.0.")
LONGEST = Constant(30000.0, "ms", why="The longest a duck lasts, as in v0.7.0.")


@dataclass(frozen=True)
class Ducked(Result):
    duck: mix.Duck | None


@command(roles={Role.PC, Role.REMOTE}, example={"db": 6.0, "ms": 2000})
@dataclass(frozen=True)
class Duck(Command):
    """db is how much lower the music goes, from 0 to 40 dB.
    ms is for how long, a whole number from 0 to 30000."""

    db: float
    ms: int

    def apply(self, state: State, /) -> Outcome[Ducked]:
        if not (0 <= self.db <= DEEPEST and 0 <= self.ms <= LONGEST):
            return Outcome(state, rejected=Rejected("session.duck_out_of_range"))
        state = ducked(state, self.db, self.ms)
        duck = state[mix.MixState].ducked
        if duck is None:
            return Outcome(state, effects=(DuckMusic(0.0, 0),), result=Ducked(None))
        back = Wait(duck.ms / 1000, lane="mix.duck")
        return Outcome(
            state, effects=(DuckMusic(duck.db, duck.ms), back), result=Ducked(duck)
        )
