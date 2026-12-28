from dataclasses import dataclass, replace
from ntpath import normcase

from ritmelli.features.library.ops.in_use import in_use
from ritmelli.features.library.ops.played import played
from ritmelli.features.library.state import LibraryState, Removed
from ritmelli.features.library.tuning import KEPT_AFTER_DELETE
from ritmelli.kernel import Effect, Outcome, Result, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.sources.effects import DownloadAudio
from ritmelli.storage.effects import (
    AudioFile,
    AudioFound,
    AudioReleased,
    DeleteAudio,
    FindAudio,
    SaveShelf,
)

SAVE = "library.save:"


@dataclass(frozen=True)
class Located(Removed):
    streams: tuple[str, ...] = ()
    phase: str = "undo"
    looking: int = 0
    reading: bool = False
    releases: tuple[str, ...] = ()
    readers: tuple[str, ...] = ()
    transfer: str | None = None
    copy: AudioFile | None = None
    discarding: bool = False


def release(stream: str) -> AudioReleased:
    return AudioReleased(stream, lane=f"library.file:{normcase(stream)}")


def pending(library: LibraryState) -> dict[str, Located]:
    return {
        e.record.id: e if isinstance(e, Located) else Located(e.record, e.before)
        for e in library.removed
    }


def opened(state: State, found: AudioFound, /) -> State:
    library = state[LibraryState]
    rows = pending(library)
    if each := rows.get(found.of.record):
        rows[found.of.record] = replace(each, readers=(*each.readers, found.stream))
        return state.put(replace(library, removed=tuple(rows.values())))
    return state


def located(state: State, find: FindAudio, stream: str = "") -> Outcome[Result]:
    if find.lane and find.lane.startswith(SAVE):
        ref = find.lane.removeprefix(SAVE)
        return Outcome(state, (DownloadAudio(ref, ref, lane=find.lane),))
    library = state[LibraryState]
    rows = pending(library)
    key = find.record
    if key not in rows:
        return Outcome(state)
    each = rows[key]
    if find.lane:
        if each.phase == "queued":
            del rows[key]
    else:
        files = (*each.streams, stream) if stream else each.streams
        readers = each.readers
        if each.reading and stream and stream not in each.releases:
            readers = (*readers, stream)
        rows[key] = replace(
            each,
            streams=files,
            looking=each.looking - 1,
            reading=False,
            readers=readers,
        )
    return Outcome(state.put(replace(library, removed=tuple(rows.values()))))


def let_go(state: State, due: Wait | None = None, /) -> Outcome[Result]:
    library = state[LibraryState]
    kept = pending(library)
    downloading = any(each.status == "running" for each in library.downloads)
    effects: list[Effect] = []
    for record in tuple(kept):
        lane = f"library.removed:{record}"
        if due and due.lane != lane:
            continue
        each = kept.pop(record)
        ref = f"shelf:{record}"
        busy = in_use(state, ref) or bool(each.readers)
        held = downloading or each.transfer or library.analyzing == record
        if held or (due and (busy or each.looking)):
            kept[record] = replace(each, phase="waiting")
            if due:
                effects.append(Wait(KEPT_AFTER_DELETE, lane=lane))
            continue
        on_shelf = played(state, ref)
        if each.copy:
            if on_shelf:
                effects.append(SaveShelf(library.shelf, (each.copy,), lane=lane))
                each = replace(each, discarding=True)
            else:
                saved = SaveShelf((*library.shelf, each.record), (each.copy,))
                effects.extend((DeleteAudio(record, True), saved, FindAudio(record)))
                effects.append(SaveShelf(library.shelf))
                each = replace(each, looking=each.looking + 1, copy=None)
        if not on_shelf:
            effects.append(DeleteAudio(record, busy, lane=lane))
        if not busy:
            effects.extend(map(release, each.streams))
        if due:
            kept[record] = replace(each, phase="queued")
            effects.append(FindAudio(record, lane=f"library.ack:{record}"))
    left = replace(library, removed=tuple(kept.values()))
    return Outcome(state.put(left), tuple(effects))
