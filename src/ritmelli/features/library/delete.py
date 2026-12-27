"""Delete a record from the shelf, and its file. The deck, or a quick sound on top,
keeps playing it, or the next deck holds it for a transition, and the file goes when
the timer finds it free, unless the record is saved again first or the library of
v0.7.0 lists the file. The file of a record under analysis waits for the end of the
analysis first. The record and the entries of its video leave the queue and the
history; the record stays out of both when it leaves the deck, unless it plays from
its stream: then its video goes to the history. A record off the shelf refuses, and
so does a delete while the shelf file did not open. As the DELETE /api/library/{iid}
in `server.py:2090-2099` of `v0.7.0`. For a while before the
file goes, restore puts the record back; a download that runs, which may have found
the file, holds it for as long again. The app that closes in that time lets it go,
unless a download runs or the analysis reads it. A delete while closing refuses."""

from dataclasses import dataclass, replace

from ritmelli.features.autoplay.ops.ask_album_tracks import ask_album_tracks
from ritmelli.features.autoplay.ops.keep_tempo import keep_tempo
from ritmelli.features.autoplay.ops.order_by_tempo import order_by_tempo
from ritmelli.features.autoplay.ops.refuse import refuse
from ritmelli.features.autoplay.state import AutoplayState, SimilarAsked, TempoAsked
from ritmelli.features.library.ops.loudness_for import loudness_for
from ritmelli.features.library.ops.read_only import read_only
from ritmelli.features.library.state import LibraryState, Record, Removed
from ritmelli.features.library.tuning import KEPT_AFTER_DELETE
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.forget import forget
from ritmelli.features.queue.ops.next_changed import next_changed
from ritmelli.features.queue.ops.retire import played_with
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import QueueState
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Command, Outcome, Rejected, Result, Role, State, command
from ritmelli.ports.clock.effects import Wait
from ritmelli.storage.effects import SaveLoudness, SaveShelf


def _tempo_to_video(state: State, record: Record, /) -> Outcome[Result]:
    if record.tempo is None or record.youtube_id is None:
        return Outcome(state)
    return keep_tempo(state, f"youtube:{record.youtube_id}", record.tempo)


def _deck_video_played(state: State, ref: str, /) -> State:
    deck, queue = state[PlaybackState].track, state[QueueState]
    if deck is None or deck.ref != ref:
        return state
    played = played_with(queue.played, video_of(state, ref))
    return state.put(replace(queue, played=played))


def _forget_video(state: State, video: str, before: State, /) -> State:
    kept = forget(state, video)
    if kept[QueueState].items == before[QueueState].items:
        return kept
    autoplay = kept[AutoplayState]
    gone = {
        each.ref
        for each in autoplay.looked_up
        if each.track and each.track.ref == video
    }
    found = tuple(each for each in autoplay.found if each.hit.ref not in {video, *gone})
    return kept if found == autoplay.found else kept.put(replace(autoplay, found=found))


def _keep(library: LibraryState, record: Record, /) -> tuple[Removed, ...]:
    others = tuple(each for each in library.removed if each.record.id != record.id)
    on_shelf = (each.id for each in library.shelf[: library.shelf.index(record)])
    off_shelf = (each.record.id for each in others if record.id not in each.before)
    return (*others, Removed(record, (*on_shelf, *off_shelf)))


@command(roles={Role.PC, Role.PHONE}, example={"id": "r1"})
@dataclass(frozen=True)
class Delete(Command):
    """id is the record."""

    id: str

    def apply(self, state: State, /) -> Outcome[Result]:
        library = state[LibraryState]
        if state[WindowState].closing:
            return Outcome(state, rejected=Rejected("delete.closing"))
        if read_only(state):
            return Outcome(state, rejected=Rejected("library.read_only"))
        shelf = tuple(each for each in library.shelf if each.id != self.id)
        if shelf == library.shelf:
            return Outcome(state, rejected=Rejected("library.missing"))
        ref = f"shelf:{self.id}"
        record = next(each for each in library.shelf if each.id == self.id)
        counted = _deck_video_played(state, ref)
        removed = _keep(library, record)
        off_shelf = counted.put(replace(library, shelf=shelf, removed=removed))
        off_shelf = forget(off_shelf, ref)
        kept = _forget_video(off_shelf, video_of(state, ref), state)
        handed = _tempo_to_video(kept, record)
        ordered = order_by_tempo(handed.state)
        left = ordered.state
        wait = Wait(KEPT_AFTER_DELETE, lane=f"library.removed:{self.id}")
        effects = (SaveShelf(shelf), *handed.effects, wait)
        if record.lufs is not None and record.youtube_id is not None:
            video = f"youtube:{record.youtube_id}"
            loudness = loudness_for(left, video, record.lufs)
            left = left.put(replace(left[LibraryState], loudness=loudness))
            effects = (*effects, SaveLoudness(loudness))
        kept = {each.qid for each in handed.state[QueueState].items}
        gone = [each for each in state[QueueState].items if each.qid not in kept]
        similar = tuple(each for each in gone if each.similar)
        left = refuse(left, similar) if similar else left
        asked = (SimilarAsked(),) if similar else ()
        events = (*next_changed(state, left), TempoAsked(), *asked)
        events = (*events, *ask_album_tracks(ordered))
        return Outcome(left, effects=effects, events=events)
