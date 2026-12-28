from dataclasses import dataclass, replace
from ntpath import basename

from ritmelli.features.library.ops.in_use import in_use
from ritmelli.features.library.ops.played import played
from ritmelli.features.library.state import LibraryState, Removed
from ritmelli.kernel import Effect, Outcome, Result, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.storage.effects import AudioReleased, DeleteAudio, FindAudio


@dataclass(frozen=True)
class Located(Removed):
    file: str = ""
    phase: str = "undo"


def release(stream: str) -> AudioReleased:
    return AudioReleased(stream, lane=f"library.file:{basename(stream)}")


def pending(library: LibraryState) -> dict[str, Located]:
    return {
        e.record.id: e if isinstance(e, Located) else Located(e.record, e.before)
        for e in library.removed
    }


def let_go(state: State, due: Wait | None = None, /) -> Outcome[Result]:
    library = state[LibraryState]
    kept = pending(library)
    downloading = any(each.status == "running" for each in library.downloads)
    effects: list[Effect] = []
    for record in tuple(kept):
        lane = f"library.removed:{record}"
        if due and due.lane != lane:
            continue
        ref = f"shelf:{record}"
        each = kept.pop(record)
        if played(state, ref):
            continue
        busy = in_use(state, ref)
        if downloading or library.analyzing == record or (due and busy):
            kept[record] = Located(each.record, (), each.file, "waiting")
            if due:
                effects.append(due)
        else:
            effects.append(DeleteAudio(record, busy, lane=None if busy else lane))
            if due:
                kept[record] = Located(each.record, (), each.file, "queued")
                effects.append(FindAudio(record, lane=f"library.ack:{record}"))
    left = replace(library, removed=tuple(kept.values()))
    return Outcome(state.put(left), tuple(effects))
