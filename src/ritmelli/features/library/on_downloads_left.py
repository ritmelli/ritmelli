from dataclasses import replace

from ritmelli.features.library.ops.download import running
from ritmelli.features.library.state import DownloadsLeft, LibraryState
from ritmelli.features.queue.ops.shelved import shelved
from ritmelli.kernel import Outcome, Result, State, message, on
from ritmelli.sources.effects import DownloadAudio
from ritmelli.storage.effects import SaveShelf


@on(DownloadsLeft)
def downloads_left(state: State, event: DownloadsLeft, /) -> Outcome[Result]:
    """A YouTube video that an older version put on the shelf is not asked for again,
    but any other link is. A start that was not counted asks for none, or a video that
    is gone would come back for ever: each shows as failed, for Try again."""
    shelf = state[LibraryState].shelf
    refs = [each.ref for each in event.downloads]
    ended = tuple(e for e in refs if shelved(state, e.removeprefix("youtube:")))
    left = [each for each in event.downloads if each.ref not in ended]
    for each in left:
        state = running(state, each.ref, each.label, each.save)
    saved = (SaveShelf(shelf, ended=ended),) if ended else ()
    if event.counted:
        sent = (DownloadAudio(each.ref, each.ref) for each in left)
        return Outcome(state, effects=(*saved, *sent))
    library, said = state[LibraryState], message(__name__, "download.not_counted")
    cards = tuple(replace(e, status="error", error=said) for e in library.downloads)
    return Outcome(state.put(replace(library, downloads=cards)), effects=saved)
