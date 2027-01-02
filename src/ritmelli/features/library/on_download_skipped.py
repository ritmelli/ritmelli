from dataclasses import replace

from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.state import DeckAsked
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import DownloadSkipped
from ritmelli.storage.effects import SaveShelf


@on(DownloadSkipped)
def download_skipped(state: State, event: DownloadSkipped, /) -> Outcome[Result]:
    """Only one a person asked to save is recorded. Another ends with no record and no
    error, since the person asked for the sound alone. No file comes to a deck that was
    left to it: it asks for its stream again, and a second refusal shows on it."""
    library, ref = state[LibraryState], event.of.ref
    job = next(each for each in library.downloads if each.id == event.of.job)
    downloads = tuple(each for each in library.downloads if each is not job)
    if job.kind == "download":
        effect = SaveShelf(library.shelf, ended=(ref,))
    else:
        downloads = (*downloads, replace(job, kind="endless"))
        effect = replace(event.of, endless=True)
    state = state.put(replace(library, downloads=downloads))
    deck = state[PlaybackState]
    match deck:
        case PlaybackState(Track(on_deck) as track, anchor=Anchor(seconds=at)) if (
            job.play and on_deck == ref
        ):
            again = DeckAsked(track, at, deck.repeat, paused=deck.status == "paused")
            return Outcome(state, effects=(effect,), events=(again,))
        case _:
            return Outcome(state, effects=(effect,))
