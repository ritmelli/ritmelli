from dataclasses import replace

from ritmelli.features.library.ops.download import take_transfer
from ritmelli.features.library.state import LibraryState
from ritmelli.features.queue.state import DownloadLost
from ritmelli.kernel import Outcome, Result, State, message, on
from ritmelli.sources.effects import DownloadFailed


@on(DownloadFailed)
def download_failed(state: State, event: DownloadFailed, /) -> Outcome[Result]:
    library = state[LibraryState]
    if not any(e.id == event.of.job for e in library.downloads):
        return Outcome(take_transfer(state, event.of.job)[0])
    said = message(__name__, "download.failed", detail=event.reason)
    downloads = tuple(
        replace(each, status="error", error=said) if each.id == event.of.job else each
        for each in library.downloads
    )
    state = state.put(replace(library, downloads=downloads))
    return Outcome(state, events=(DownloadLost(event.of.ref, event.reason),))
