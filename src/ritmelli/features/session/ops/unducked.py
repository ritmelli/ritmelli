from ritmelli.audio.effects import DuckMusic
from ritmelli.features.mix.ops.ducked import ducked
from ritmelli.kernel import Effect, Outcome, Result, State

OFF = 0


def unducked(state: State, /, *effects: Effect) -> Outcome[Result]:
    return Outcome(ducked(state, OFF, OFF), effects=(DuckMusic(0.0, 0), *effects))
