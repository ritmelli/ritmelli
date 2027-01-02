from dataclasses import replace

from ritmelli.features.library.ops.left_to_file import left_to_file
from ritmelli.features.library.state import Download, DownloadAsked, LibraryState
from ritmelli.features.queue.ops.shelved import shelved
from ritmelli.kernel import Effect, State
from ritmelli.sources.effects import DownloadAudio
from ritmelli.storage.effects import SaveShelf


def running(state: State, ref: str, label: str, save: bool, /) -> State:
    library = state[LibraryState]
    waits, kind = left_to_file(state, ref), "save" if save else "download"
    asked = Download(ref, kind, label, "running", 0.0, None, None, waits, 0.0)
    others = tuple(each for each in library.downloads if each.id != ref)
    return state.put(replace(library, downloads=(*others, asked)))


def download(
    state: State, ref: str, label: str, save: bool = False, /
) -> tuple[State, tuple[Effect, ...]]:
    """One that runs already goes on, and its starts count again."""
    if shelved(state, ref.removeprefix("youtube:")):
        return state, ()
    library = state[LibraryState]
    runs = {e.id: e.label for e in library.downloads if e.status == "running"}
    left = {e.id: e.kind for e in library.downloads if e.status != "done"}
    kind = left.get(ref, "download")
    kind = "save" if save and kind == "download" else kind
    asked = DownloadAsked(ref, runs.get(ref, label), kind != "download")
    saved = SaveShelf(library.shelf, asked=(asked,))
    if ref in runs:
        jobs = (replace(e, kind=kind) if e.id == ref else e for e in library.downloads)
        return state.put(replace(library, downloads=tuple(jobs))), (saved,)
    return running(state, ref, label, asked.save), (saved, DownloadAudio(ref, ref))
