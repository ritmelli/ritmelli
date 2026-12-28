from dataclasses import replace

from ritmelli.features.library.ops.left_to_file import left_to_file
from ritmelli.features.library.ops.let_go import SAVE, pending, release
from ritmelli.features.library.state import (
    Download,
    DownloadAsked,
    LibraryState,
    Record,
)
from ritmelli.features.library.tuning import KEPT_AFTER_DELETE
from ritmelli.features.queue.ops.shelved import shelved
from ritmelli.kernel import Effect, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.sources.effects import DownloadAudio
from ritmelli.storage.effects import FindAudio, SaveShelf


def running(state: State, ref: str, label: str, /) -> State:
    library = state[LibraryState]
    waits = left_to_file(state, ref)
    asked = Download(ref, "download", label, "running", 0.0, None, None, waits, 0.0)
    others = tuple(each for each in library.downloads if each.id != ref)
    return state.put(replace(library, downloads=(*others, asked)))


def take_transfer(state: State, ref: str, /) -> tuple[State, Record | None]:
    library = state[LibraryState]
    rows = pending(library)
    for key, each in rows.items():
        if each.transfer == ref:
            rows[key] = replace(each, transfer=None)
            left = replace(library, removed=tuple(rows.values()))
            return state.put(left), each.record
    return state, None


def download(state: State, ref: str, label: str, /) -> tuple[State, tuple[Effect, ...]]:
    """A running transfer continues. If storage could already be discarding a copy,
    the lookup waits behind that write before the next transfer can reuse its file."""
    if shelved(state, ref.removeprefix("youtube:")):
        return state, ()
    library = state[LibraryState]
    runs = {e.id: e.label for e in library.downloads if e.status == "running"}
    asked = DownloadAsked(ref, runs.get(ref, label))
    saved = SaveShelf(library.shelf, asked=(asked,))
    if ref in runs:
        return state, (saved,)
    state, transfer = take_transfer(state, ref)
    if transfer:
        return running(state, ref, label), (saved,)
    removed = pending(library)
    lane = f"{SAVE}{ref}" if removed else None
    job: Effect = DownloadAudio(ref, ref, lane=lane)
    waits: list[Wait] = []
    for key, each in removed.items():
        if each.discarding:
            job = FindAudio(key, lane=lane)
        waits.extend(Wait(0.0, lane=release(s).lane) for s in each.streams)
        if each.phase == "queued":
            removed[key] = replace(each, phase="waiting")
            waits.append(Wait(KEPT_AFTER_DELETE, lane=f"library.removed:{key}"))
    held = state.put(replace(library, removed=tuple(removed.values())))
    return running(held, ref, label), (*waits, saved, job)
