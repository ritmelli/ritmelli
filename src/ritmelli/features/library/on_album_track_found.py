from dataclasses import replace

from ritmelli.features.library.ops.played import played
from ritmelli.features.library.ops.video_title import video_title
from ritmelli.features.library.state import LibraryState
from ritmelli.features.library.tuning import COVER_STEP
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.clock.effects import Wait
from ritmelli.sources.effects import AlbumTrackFound
from ritmelli.storage.effects import SaveShelf


@on(AlbumTrackFound)
def album_track_found(state: State, event: AlbumTrackFound, /) -> Outcome[Result]:
    library, wait = state[LibraryState], Wait(COVER_STEP, lane="library.covers")
    hit = event.of.hit
    record = played(state, hit.ref)
    if record is None:
        return Outcome(state, effects=(wait,))
    unasked = record.title != hit.title
    renamed = record.title != video_title(state, record)
    if event.track is None and unasked and renamed and event.of.tag == "cover":
        by_name = replace(event.of, hit=replace(hit, title=record.title))
        return Outcome(state, effects=(by_name,))
    looked = replace(record, cover_looked_up=True)
    if (track := event.track) is not None:
        title = record.title if unasked or renamed else track.title
        looked = replace(looked, album_title=title, album_artist=track.artist)
        if track.cover is not None:
            looked = replace(looked, thumb=track.cover, video_thumb=record.thumb)
    shelf = tuple(looked if each is record else each for each in library.shelf)
    kept = state.put(replace(library, shelf=shelf))
    return Outcome(kept, effects=(SaveShelf(shelf), wait))
