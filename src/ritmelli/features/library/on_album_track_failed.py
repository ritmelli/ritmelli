from ritmelli.features.library.on_album_track_found import album_track_found
from ritmelli.features.library.tuning import COVER_RETRY
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.clock.effects import Wait
from ritmelli.sources.effects import AlbumTrackFailed, AlbumTrackFound


@on(AlbumTrackFailed)
def album_track_failed(state: State, event: AlbumTrackFailed, /) -> Outcome[Result]:
    if event.of.lane is not None:
        return album_track_found(state, AlbumTrackFound(event.of, None))
    return Outcome(state, effects=(Wait(COVER_RETRY, lane="library.covers"),))
