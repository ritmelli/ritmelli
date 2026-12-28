"""Put back a record that a delete took off the shelf, whole and in its place, with
nothing to download. The app keeps it for a while after the delete; past that, this
refuses unless the song is back. Before expiry the old record replaces a new save."""

from dataclasses import dataclass, replace

from ritmelli.features.library.ops.let_go import pending
from ritmelli.features.library.ops.played import played
from ritmelli.features.library.state import LibraryState
from ritmelli.features.queue.ops.renamed import renamed
from ritmelli.kernel import Command, Outcome, Rejected, Result, Role, State, command
from ritmelli.ports.clock.effects import Wait
from ritmelli.storage.effects import SaveShelf


@command(roles={Role.PC, Role.PHONE}, example={"id": "r1"})
@dataclass(frozen=True)
class Restore(Command):
    """id is the record."""

    id: str

    def apply(self, state: State, /) -> Outcome[Result]:
        library, on_shelf = state[LibraryState], played(state, f"shelf:{self.id}")
        back = pending(library).get(self.id)
        if back is None or back.phase != "undo":
            refused = None if on_shelf else Rejected("restore.too_late")
            return Outcome(state, rejected=refused)
        others = tuple(each for each in library.shelf if each.id != self.id)
        place = sum(each.id in back.before for each in others)
        shelf = (*others[:place], back.record, *others[place:])
        removed = tuple(e for e in library.removed if e.record.id != self.id)
        analyzed = tuple(e for e in library.analyzed if e != self.id)
        kept = replace(library, shelf=shelf, removed=removed, analyzed=analyzed)
        state = state.put(kept)
        restored = renamed(state, back.record) if on_shelf else state
        ended = (f"youtube:{video}",) if (video := back.record.youtube_id) else ()
        cancel = Wait(0.0, lane=f"library.removed:{self.id}")
        return Outcome(restored, effects=(SaveShelf(shelf, ended=ended), cancel))
