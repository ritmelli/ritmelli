"""Put back a record that a delete took off the shelf, whole and in its place, with
nothing to download. The app keeps it for a while after the delete; past that, this
refuses unless the song is back. Before expiry the old record replaces a new save."""

from dataclasses import dataclass, replace

from ritmelli.features.library.ops.let_go import pending
from ritmelli.features.library.ops.played import played
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.renamed import renamed
from ritmelli.features.queue.state import RecordReady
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
        rows = pending(library)
        back = rows.get(self.id)
        if back is None or back.phase != "undo":
            refused = None if on_shelf else Rejected("restore.too_late")
            return Outcome(state, rejected=refused)
        others = tuple(each for each in library.shelf if each.id != self.id)
        place = sum(each.id in back.before for each in others)
        shelf = (*others[:place], back.record, *others[place:])
        ended = (f"youtube:{video}",) if (video := back.record.youtube_id) else ()
        job = next((e for e in library.downloads if e.id in ended), None)
        transfer = job.id if job and job.status == "running" else back.transfer
        rows[self.id] = replace(back, phase="waiting", transfer=transfer)
        analyzed = tuple(e for e in library.analyzed if e != self.id)
        downloads = tuple(e for e in library.downloads if e.id not in ended)
        kept = replace(library, shelf=shelf, removed=tuple(rows.values()))
        state = state.put(replace(kept, analyzed=analyzed, downloads=downloads))
        restored = renamed(state, back.record) if on_shelf else state
        cancel = Wait(0.0, lane=f"library.removed:{self.id}")
        effects = (SaveShelf(shelf, ended=ended), cancel)
        match restored[PlaybackState]:
            case PlaybackState(Track(ref), starting=True) as deck if (
                job and job.play and ref == job.id
            ):
                ready = RecordReady(ref, back.record, deck.error)
                return Outcome(restored, effects, events=(ready,))
            case _:
                return Outcome(restored, effects)
