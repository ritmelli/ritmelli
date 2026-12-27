from dataclasses import replace

from ritmelli.features.library.ops.in_use import in_use
from ritmelli.features.library.ops.played import played
from ritmelli.features.library.state import LibraryState, Removed
from ritmelli.kernel import Effect, Outcome, Result, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.storage.effects import DeleteAudio


class Expired(Removed):
    """Only the file still waits. A restore can no longer take the record."""


def let_go(state: State, due: tuple[Removed, Wait] | None, /) -> Outcome[Result]:
    library = state[LibraryState]
    downloading = any(each.status == "running" for each in library.downloads)
    kept: list[Removed] = []
    effects: list[Effect] = []
    for each in library.removed:
        if due and each is not due[0]:
            kept.append(each)
            continue
        record = each.record.id
        ref = f"shelf:{record}"
        if played(state, ref):
            continue
        busy = in_use(state, ref)
        if downloading or library.analyzing == record or (due and busy):
            kept.append(Expired(each.record, ()))
            if due:
                effects.append(due[1])
        else:
            effects.append(DeleteAudio(record, busy))
    return Outcome(state.put(replace(library, removed=tuple(kept))), tuple(effects))
