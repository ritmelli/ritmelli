"""Put back a record that a delete took off the shelf, whole and in its place, with
nothing to download. The app keeps it for a while after the delete; past that, this
refuses. The record takes the place of one saved again since, and the deck and the
queue take its name. What left the queue and the history with it stays out. A record
that is back already stays as it is."""

from dataclasses import dataclass, replace

from ritmelli.features.autoplay.ops.take_tempos import take_tempos
from ritmelli.features.autoplay.state import AutoplayState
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
        removed, shelf = state[LibraryState].removed, state[LibraryState].shelf
        others = [each for each in shelf if each.id != self.id]
        gone = next((each for each in removed if each.record.id == self.id), None)
        if gone is None or self.id in gone.before:
            late = Rejected("restore.too_late") if len(others) == len(shelf) else None
            return Outcome(state, rejected=late)
        [record] = take_tempos((gone.record,), state[AutoplayState].analyzed)
        at = [*(each.id in gone.before for each in others), False].index(False)
        back = (*others[:at], record, *others[at:])
        left = tuple(each for each in removed if each != gone)
        saved = state.put(replace(state[LibraryState], shelf=back, removed=left))
        ended = (f"youtube:{self.id}",)
        return Outcome(renamed(saved, record), effects=(SaveShelf(back, ended=ended),))
