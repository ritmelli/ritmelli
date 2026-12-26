from dataclasses import replace

from ritmelli.features.autoplay.state import TempoAsked
from ritmelli.features.library.ops.analysis_ended import analysis_ended
from ritmelli.features.library.ops.analysis_if_due import (
    analysis_if_due,
    ask_or_wait,
    deck_analysis_if_due,
)
from ritmelli.features.library.ops.in_use import in_use
from ritmelli.features.library.ops.played import played
from ritmelli.features.library.ops.tuning import RETRY
from ritmelli.features.library.state import LibraryState, Removed
from ritmelli.features.library.tuning import COVER_STEP
from ritmelli.features.playback.ops.plays import plays
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.sources.effects import FindAlbumTrack, Hit
from ritmelli.storage.effects import DeleteAudio, SaveShelf


@on(Waited)
def waited(state: State, event: Waited, /) -> Outcome[Result]:
    if event.of.lane == "library.covers":
        return _next_cover(state)
    library, deck = state[LibraryState], state[PlaybackState]
    for each in library.removed:
        if event.of.lane == f"library.removed:{each.record.id}":
            return _file_goes(state, each, event.of)
    kept = tuple(
        each for each in library.analyzed if event.of.lane != f"library.failed:{each}"
    )
    if kept != library.analyzed:
        freed = deck_analysis_if_due(state.put(replace(library, analyzed=kept)))
        return replace(freed, events=(TempoAsked(),))
    if event.of.lane == "library.analyze" and library.analyzing is not None:
        return _look_again(state, library.analyzing)
    match deck:
        case PlaybackState(track=Track(ref=ref)) if (
            plays(deck)
            and ref == library.listen_ref
            and event.of.lane == "library.listen"
        ):
            record = played(state, ref)
            gone = replace(library, shelf=tuple(e.record for e in library.removed))
            if record is None and played(state.put(gone), ref):
                return Outcome(state, effects=(Wait(RETRY, lane="library.listen"),))
        case _:
            record = None
    if record is None:
        return Outcome(state)
    shelf = tuple(
        replace(each, plays=each.plays + 1, played_at=event.at)
        if each is record
        else each
        for each in library.shelf
    )
    point = library.listen_from + library.listen_left
    lap = record.duration
    if not lap:
        counted = replace(library, shelf=shelf, listen_from=point, listen_left=0.0)
        return analysis_if_due(state.put(counted), record, (SaveShelf(shelf),))
    again = replace(library, shelf=shelf, listen_from=point % lap, listen_left=lap)
    wait = Wait(lap, lane="library.listen")
    return analysis_if_due(state.put(again), record, (SaveShelf(shelf), wait))


def _file_goes(state: State, gone: Removed, wait: Wait, /) -> Outcome[Result]:
    library, record = state[LibraryState], gone.record.id
    downloads = any(each.status == "running" for each in library.downloads)
    if downloads or library.analyzing == record:
        return Outcome(state, effects=(wait,))
    removed = tuple(each for each in library.removed if each is not gone)
    left, ref = state.put(replace(library, removed=removed)), f"shelf:{record}"
    if played(left, ref):
        return Outcome(left)
    listed = SaveShelf(library.shelf, waiting=(record,))
    return Outcome(left, effects=(listed, DeleteAudio(record, in_use(left, ref))))


def _look_again(state: State, record: str, /) -> Outcome[Result]:
    found = played(state, f"shelf:{record}")
    if found is None or found.tempo is not None:
        return analysis_ended(state, record)
    return Outcome(state, effects=(ask_or_wait(state, record),))


def _next_cover(state: State, /) -> Outcome[Result]:
    record = next(
        (
            each
            for each in state[LibraryState].shelf
            if not each.cover_looked_up and each.duration and each.youtube_id
        ),
        None,
    )
    if record is None:
        return Outcome(state, effects=(Wait(COVER_STEP, lane="library.covers"),))
    ref = f"youtube:{record.youtube_id}"
    hit = Hit(ref, record.title, record.duration, record.channel, record.thumb)
    return Outcome(state, effects=(FindAlbumTrack(hit, None, tag="cover"),))
