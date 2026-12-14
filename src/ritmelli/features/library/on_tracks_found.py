from dataclasses import dataclass, replace

from ritmelli.features.library.ops.download import download
from ritmelli.features.library.state import LibraryState
from ritmelli.kernel import Outcome, Rejected, Result, State, on
from ritmelli.sources.effects import Hit, TracksFound


@dataclass(frozen=True)
class Found(Result):
    hits: tuple[Hit, ...]


@on(TracksFound)
def tracks_found(state: State, event: TracksFound, /) -> Outcome[Found]:
    state = state.put(replace(state[LibraryState], youtube_down=False))
    if event.of.tag != "save":
        return Outcome(state, result=Found(event.hits))
    if not event.hits:
        return Outcome(state, rejected=Rejected("save.not_found"))
    state, effects = download(state, event.hits[0].ref, event.hits[0].title, False)
    return Outcome(state, effects=effects)
