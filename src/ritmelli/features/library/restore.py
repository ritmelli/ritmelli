"""Put back a record that a delete took off the shelf, whole and in its place, with
nothing to download. The app keeps it for a while after the delete; past that, this
refuses. The record takes the place of one saved again since, and the deck and the
queue take its name. That save took its file, so if it failed, the song downloads
again. What left the queue and the history with it stays out. A record that is back
already stays as it is."""

from dataclasses import dataclass, replace

from ritmelli.features.autoplay.ops.take_tempos import take_tempos
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.ops.download import running
from ritmelli.features.library.state import LibraryState
from ritmelli.features.queue.ops.renamed import renamed
from ritmelli.kernel import Command, Outcome, Rejected, Result, Role, State, command
from ritmelli.sources.effects import DownloadAudio
from ritmelli.storage.effects import SaveShelf


@command(roles={Role.PC, Role.PHONE}, example={"id": "r1"})
@dataclass(frozen=True)
class Restore(Command):
    """id is the record."""

    id: str

    def apply(self, state: State, /) -> Outcome[Result]:
        library, ref = state[LibraryState], f"youtube:{self.id}"
        others = [each for each in library.shelf if each.id != self.id]
        gone = next((e for e in library.removed if e.record.id == self.id), None)
        if gone is None:
            off = len(others) == len(library.shelf)
            late = Rejected("restore.too_late") if off else None
            return Outcome(state, rejected=late)
        [record] = take_tempos((gone.record,), state[AutoplayState].analyzed)
        at = [*(each.id in gone.before for each in others), False].index(False)
        back = (*others[:at], record, *others[at:])
        left = tuple(each for each in library.removed if each != gone)
        saved, again = state.put(replace(library, shelf=back, removed=left)), ()
        if any(each.id == ref and each.status == "error" for each in library.downloads):
            saved, again = running(saved, ref, record.title), (DownloadAudio(ref, ref),)
        effects = (SaveShelf(back, ended=(ref,)), *again)
        return Outcome(renamed(saved, record), effects=effects)
