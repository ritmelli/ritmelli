from dataclasses import replace

from ritmelli.features.library.ops.played import played
from ritmelli.features.library.state import LibraryState
from ritmelli.features.library.tuning import COVER_STEP
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.clock.effects import Wait
from ritmelli.sources.effects import AlbumTrackFound
from ritmelli.storage.effects import SaveShelf


@on(AlbumTrackFound)
def album_track_found(state: State, event: AlbumTrackFound, /) -> Outcome[Result]:
    library, wait = state[LibraryState], Wait(COVER_STEP, lane="library.covers")
    record = played(state, event.of.hit.ref)
    if record is None or event.of.tag != "cover":
        return Outcome(state, effects=(wait,))
    looked = replace(record, cover_looked_up=True)
    if (track := event.track) is not None:
        renamed = record.title != event.of.hit.title
        title = record.title if renamed else track.title
        looked = replace(looked, album_title=title, album_artist=track.artist)
        if track.cover is not None:
            looked = replace(looked, thumb=track.cover, video_thumb=record.thumb)
    shelf = tuple(looked if each is record else each for each in library.shelf)
    kept = state.put(replace(library, shelf=shelf))
    return Outcome(kept, effects=(SaveShelf(shelf), wait))
