"""Put back a record that a delete took off the shelf, whole and in its place, with
nothing to download. The app keeps it for a while after the delete; past that, this
refuses unless the song is already on the shelf. A save in the meantime gives
way to the old record. Queue and history entries stay gone."""

from dataclasses import dataclass, replace

from ritmelli.features.library.ops.let_go import Expired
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
        if back is None or isinstance(back, Expired):
            refused = None if on_shelf else Rejected("restore.too_late")
            return Outcome(state, rejected=refused)
        others = tuple(each for each in library.shelf if each.id != self.id)
        later = (n for n, each in enumerate(others) if each.id not in back.before)
        place = next(later, len(others))
        shelf = (*others[:place], back.record, *others[place:])
        library = replace(
            library,
            shelf=shelf,
            removed=tuple(each for each in library.removed if each is not back),
            analyzed=tuple(each for each in library.analyzed if each != self.id),
        )
        restored = state.put(library)
        if on_shelf:
            restored = renamed(restored, back.record)
        video = back.record.youtube_id
        ended = (f"youtube:{video}",) if video is not None else ()
        return Outcome(restored, effects=(SaveShelf(shelf, ended=ended),))
