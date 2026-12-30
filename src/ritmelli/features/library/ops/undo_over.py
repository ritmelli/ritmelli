from dataclasses import replace

from ritmelli.features.library.ops.in_use import in_use
from ritmelli.features.library.ops.tuning import UNDO
from ritmelli.features.library.state import LibraryState, Removed
from ritmelli.kernel import Effect, Outcome, Result, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.storage.effects import DeleteAudio


def undo_wait(record: str, /) -> Wait:
    return Wait(UNDO, lane=f"library.removed:{record}")


def _running(library: LibraryState, /) -> list[str]:
    return [each.id for each in library.downloads if each.status == "running"]


def _file_goes(state: State, record: str, /) -> tuple[Effect, ...]:
    """The sound closes a file a little after the deck leaves it. Windows refuses the
    delete until then, so the file also goes at the release."""
    if any(each.id == record for each in state[LibraryState].shelf):
        return ()
    at_release = DeleteAudio(record, in_use=True)
    if in_use(state, f"shelf:{record}"):
        return (at_release,)
    return (at_release, DeleteAudio(record, in_use=False))


def undo_over(state: State, gone: Removed, /) -> Outcome[Result]:
    """While its file still waits, the record stays in removed, before itself: a place
    that no shelf has, so restore does not take it."""
    library, record = state[LibraryState], gone.record.id
    left = tuple(each for each in library.removed if each != gone)
    if record == library.analyzing or _running(library):
        left = (*left, replace(gone, before=(record,)))
        effects = (undo_wait(record),)
    else:
        effects = _file_goes(state, record)
    return Outcome(state.put(replace(library, removed=left)), effects=effects)


def undo_closed(state: State, /) -> tuple[State, tuple[Effect, ...]]:
    """As the app closes, each file goes at once. One that downloads again stays: the
    next start asks for that download again, and it takes the file."""
    library = state[LibraryState]
    if not library.removed:
        return state, ()
    again, ids = _running(library), [each.record.id for each in library.removed]
    going = [each for each in ids if f"youtube:{each}" not in again]
    effects = tuple(effect for each in going for effect in _file_goes(state, each))
    return state.put(replace(library, removed=())), effects
