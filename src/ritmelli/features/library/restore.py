"""Put back a record that a delete took off the shelf, whole and in its place, with
nothing to download. The app keeps it for a while after the delete; past that, this
refuses. Saved again in the meantime, the record of before takes the place of the new
one. With no delete to undo, a record on the shelf stays as it is, so an undo pressed
on two pages works on both. The entries that left the queue with it do not come back.
v0.7.0 had no way back."""

from dataclasses import dataclass, replace

from ritmelli.features.library.ops.played import played
from ritmelli.features.library.state import LibraryState
from ritmelli.features.queue.ops.renamed import renamed
from ritmelli.kernel import Command, Outcome, Rejected, Result, Role, State, command
from ritmelli.storage.effects import SaveShelf


@command(roles={Role.PC, Role.PHONE}, example={"id": "r1"})
@dataclass(frozen=True)
class Restore(Command):
    """id is the record."""

    id: str

    def apply(self, state: State, /) -> Outcome[Result]:
        library, on_shelf = state[LibraryState], played(state, f"shelf:{self.id}")
        same = (each for each in library.removed if each.record.id == self.id)
        back = next(same, None)
        if back is None:
            refused = None if on_shelf else Rejected("restore.too_late")
            return Outcome(state, rejected=refused)
        others = tuple(each for each in library.shelf if each.id != self.id)
        after = (n for n, each in enumerate(others) if each.id not in back.before)
        place = next(after, len(others))
        shelf = (*others[:place], back.record, *others[place:])
        restored = replace(
            library,
            shelf=shelf,
            removed=tuple(each for each in library.removed if each is not back),
            analyzed=tuple(each for each in library.analyzed if each != self.id),
        )
        named = renamed(state.put(restored), back.record)
        return Outcome(named, effects=(SaveShelf(shelf),))
