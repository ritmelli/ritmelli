from dataclasses import replace

from ritmelli.features.library.state import LibraryState
from ritmelli.features.queue.state import DownloadLost
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import DownloadSkipped
from ritmelli.storage.effects import SaveShelf

NO_FILE = "it is a live stream, so no file comes to play in its place"


@on(DownloadSkipped)
def download_skipped(state: State, event: DownloadSkipped, /) -> Outcome[Result]:
    """Only one a person asked to save is recorded. Another ends with no record and no
    error, since the person asked for the sound alone. No deck waits for the file."""
    library, ref = state[LibraryState], event.of.ref
    job = next(each for each in library.downloads if each.id == event.of.job)
    if job.kind == "download":
        after = replace(job, status="done")
        effect = SaveShelf(library.shelf, ended=(ref,))
    else:
        after = replace(job, kind="endless")
        effect = replace(event.of, endless=True)
    downloads = tuple(after if each is job else each for each in library.downloads)
    state = state.put(replace(library, downloads=downloads))
    return Outcome(state, effects=(effect,), events=(DownloadLost(ref, NO_FILE),))
