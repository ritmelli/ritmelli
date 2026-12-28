from dataclasses import replace

from ritmelli.features.library.ops.left_to_file import left_to_file
from ritmelli.features.library.state import Download, DownloadAsked, LibraryState
from ritmelli.features.queue.ops.shelved import shelved
from ritmelli.features.queue.ops.video_id import video_target
from ritmelli.kernel import Effect, State
from ritmelli.sources.effects import DownloadAudio
from ritmelli.storage.effects import SaveShelf


def running(state: State, ref: str, label: str, /) -> State:
    library = state[LibraryState]
    waits = left_to_file(state, ref)
    asked = Download(ref, "download", label, "running", 0.0, None, None, waits, 0.0)
    others = tuple(each for each in library.downloads if each.id != ref)
    return state.put(replace(library, downloads=(*others, asked)))


def _target(ref: str, /) -> str:
    given = ref.removeprefix("youtube:")
    video, direct = video_target(given)
    return video or direct or given


def download(state: State, ref: str, label: str, /) -> tuple[State, tuple[Effect, ...]]:
    """One that runs already goes on, and its starts count again."""
    target = _target(ref)
    if shelved(state, target):
        return state, ()
    library = state[LibraryState]
    runs = {e.id: e.label for e in library.downloads if e.status == "running"}
    ref = next((job for job in runs if _target(job) == target), ref)
    asked = DownloadAsked(ref, runs.get(ref, label))
    saved = SaveShelf(library.shelf, asked=(asked,))
    if ref in runs:
        return state, (saved,)
    return running(state, ref, label), (saved, DownloadAudio(ref, ref))
