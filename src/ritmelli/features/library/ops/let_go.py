from dataclasses import replace

from ritmelli.features.library.ops.in_use import in_use
from ritmelli.features.library.ops.played import played
from ritmelli.features.library.state import LibraryState, Removed
from ritmelli.kernel import Outcome, Result, State
from ritmelli.storage.effects import DeleteAudio


def let_go(state: State, given: tuple[Removed, ...], /) -> Outcome[Result]:
    """A download that runs may have found one of the files, so it holds them all. The
    analysis holds the one it reads."""
    library = state[LibraryState]
    if not given or any(each.status == "running" for each in library.downloads):
        return Outcome(state)
    gone = [each for each in given if each.record.id != library.analyzing]
    removed = tuple(each for each in library.removed if each not in gone)
    left = state.put(replace(library, removed=removed))
    refs = {each.record.id: f"shelf:{each.record.id}" for each in gone}
    off_shelf = {each: ref for each, ref in refs.items() if not played(left, ref)}
    deleted = (DeleteAudio(each, in_use(left, ref)) for each, ref in off_shelf.items())
    return Outcome(left, effects=tuple(deleted))
