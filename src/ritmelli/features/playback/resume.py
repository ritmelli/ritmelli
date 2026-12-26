"""Resume: the paused deck plays on, and a record at its end plays again from 0. A
deck paused while its record loads goes back to loading, from its start second. An idle
deck plays the last record of the history again, from 0, unless the app is closing, and
it leaves the history; with an empty history, resume refuses. See the POST /api/resume
in `server.py:2174-2177` of `v0.7.0` and `engine.py:3448-3457` of `v0.7.0`, where an
idle deck did nothing.
In the wait for the internet, resume tries again at once.
"""

from dataclasses import dataclass

from ritmelli.features.playback.ops.resumed import resumed
from ritmelli.kernel import Command, Outcome, Result, Role, State, command


@command(roles={Role.PC, Role.PHONE, Role.REMOTE}, example={})
@dataclass(frozen=True)
class Resume(Command):
    def apply(self, state: State, /) -> Outcome[Result]:
        return resumed(state)
