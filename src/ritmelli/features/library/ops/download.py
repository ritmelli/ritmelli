from dataclasses import replace

from ritmelli.features.library.ops.left_to_file import left_to_file
from ritmelli.features.library.ops.undo_over import saved_again
from ritmelli.features.library.state import Download, DownloadAsked, LibraryState
from ritmelli.features.queue.ops.shelved import shelved
from ritmelli.kernel import Effect, State
from ritmelli.sources.effects import DownloadAudio
from ritmelli.storage.effects import SaveShelf


def running(state: State, ref: str, label: str, /) -> State:
    library = state[LibraryState]
    waits = left_to_file(state, ref)
    asked = Download(ref, "download", label, "running", 0.0, None, None, waits, 0.0)
    others = tuple(each for each in library.downloads if each.id != ref)
    return state.put(replace(library, downloads=(*others, asked)))


def download(state: State, ref: str, label: str, /) -> tuple[State, tuple[Effect, ...]]:
    """One that runs already goes on, and its starts count again."""
    if shelved(state, ref.removeprefix("youtube:")):
        return state, ()
    library = state[LibraryState]
    runs = {e.id: e.label for e in library.downloads if e.status == "running"}
    asked = DownloadAsked(ref, runs.get(ref, label))
    saved = SaveShelf(library.shelf, asked=(asked,))
    if ref in runs:
        return state, (saved,)
    state, gone = saved_again(state, ref.removeprefix("youtube:"))
    return running(state, ref, label), (*gone, saved, DownloadAudio(ref, ref))
