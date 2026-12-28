from dataclasses import replace

from ritmelli.audio.effects import FileReleased
from ritmelli.features.library.ops.let_go import pending
from ritmelli.features.library.state import LibraryState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.storage.effects import AudioReleased


@on(FileReleased)
def file_released(state: State, event: FileReleased, /) -> Outcome[Result]:
    library = state[LibraryState]
    rows = pending(library)
    held = False
    for key, each in rows.items():
        if each.looking or event.stream in each.streams:
            held = True
            if each.reader == event.stream:
                rows[key] = replace(each, reader="")
            elif each.reading:
                rows[key] = replace(each, releases=(*each.releases, event.stream))
    if held:
        return Outcome(state.put(replace(library, removed=tuple(rows.values()))))
    return Outcome(state, effects=(AudioReleased(event.stream),))
