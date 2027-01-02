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
    runs = {e.id: e for e in library.downloads if e.status == "running"}
    if ref not in runs:
        saved = SaveShelf(library.shelf, asked=(DownloadAsked(ref, label, save),))
        return running(state, ref, label, save), (saved, DownloadAudio(ref, ref))
    job = runs[ref]
    after = replace(job, kind="save") if save and job.kind == "download" else job
    asked = DownloadAsked(ref, job.label, after.kind != "download")
    jobs = tuple(after if each is job else each for each in library.downloads)
    saved = SaveShelf(library.shelf, asked=(asked,))
    return state.put(replace(library, downloads=jobs)), (saved,)
