from ritmelli.features.library.ops.download import running
from ritmelli.features.library.state import DownloadsLeft, LibraryState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import DownloadAudio
from ritmelli.storage.effects import SaveShelf


@on(DownloadsLeft)
def downloads_left(state: State, event: DownloadsLeft, /) -> Outcome[Result]:
    """One write for all of them, which also counts this start. A song that an older
    version put on the shelf is not asked for again."""
    shelf = state[LibraryState].shelf
    here = {f"youtube:{record.youtube_id}" for record in shelf}
    left = [each for each in event.downloads if each.ref not in here]
    ended = tuple(each.ref for each in event.downloads if each.ref in here)
    for each in left:
        state = running(state, each.ref, each.label)
    sent = (DownloadAudio(each.ref, each.ref) for each in left)
    return Outcome(state, effects=(SaveShelf(shelf, ended=ended), *sent))
