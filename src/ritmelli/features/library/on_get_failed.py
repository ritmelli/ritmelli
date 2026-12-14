from dataclasses import replace

from ritmelli.features.library.on_got import Checked
from ritmelli.features.library.state import LibraryState
from ritmelli.kernel import Outcome, State, on
from ritmelli.ports.http.effects import GetFailed


@on(GetFailed)
def get_failed(state: State, _event: GetFailed, /) -> Outcome[Checked]:
    unreached = replace(state[LibraryState], youtube_down=True)
    return Outcome(state.put(unreached), result=Checked(True))
