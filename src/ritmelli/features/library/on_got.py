from dataclasses import dataclass, replace

from ritmelli.features.library.state import LibraryState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.http.effects import Got


@dataclass(frozen=True)
class Checked(Result):
    down: bool


@on(Got)
def got(state: State, _event: Got, /) -> Outcome[Checked]:
    answered = replace(state[LibraryState], youtube_down=False)
    return Outcome(state.put(answered), result=Checked(False))
