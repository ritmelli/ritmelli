from dataclasses import replace

from ritmelli.features.library.ops.in_use import in_use
from ritmelli.features.library.ops.tuning import UNDO
from ritmelli.features.library.state import LibraryState, Removed
from ritmelli.kernel import Effect, Outcome, Result, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.storage.effects import DeleteAudio


def undo_wait(record: str, /) -> Wait:
    return Wait(UNDO, lane=f"library.removed:{record}")


def file_waits(state: State, record: str, /) -> bool:
    """Whether the file stays for the undo of its record. One saved again comes before
    itself, a place that no shelf has: it can still come back, but over the new file."""
    removed = state[LibraryState].removed
    return any(e.record.id == record and record not in e.before for e in removed)


def _file_goes(state: State, record: str, /) -> tuple[Effect, ...]:
    """A measure that reads the file asks for its delete at the end. The sound closes a
    file a little after the deck leaves it. Windows refuses the delete until then, so
    the file also goes at the release."""
    if not file_waits(state, record) or record == state[LibraryState].analyzing:
        return ()
    at_release = DeleteAudio(record, in_use=True)
    if in_use(state, f"shelf:{record}"):
        return (at_release,)
    return (at_release, DeleteAudio(record, in_use=False))


def saved_again(state: State, record: str, /) -> tuple[State, tuple[Effect, ...]]:
    """A download keeps a file that is there, even a damaged one, so the file of a
    removed record goes before the song downloads again."""
    library = state[LibraryState]
    removed = tuple(
        replace(e, before=(*e.before, record)) if e.record.id == record else e
        for e in library.removed
    )
    return state.put(replace(library, removed=removed)), _file_goes(state, record)


def undo_over(state: State, gone: Removed, /) -> Outcome[Result]:
    library = state[LibraryState]
    left = tuple(each for each in library.removed if each != gone)
    over = state.put(replace(library, removed=left))
    return Outcome(over, effects=_file_goes(state, gone.record.id))


def undo_closed(state: State, /) -> tuple[State, tuple[Effect, ...]]:
    """As the app closes, each file goes at once. One that the sound holds can stay,
    because the app does not wait for its release."""
    library = state[LibraryState]
    ids = [each.record.id for each in library.removed]
    effects = tuple(effect for each in ids for effect in _file_goes(state, each))
    return state.put(replace(library, removed=())), effects
