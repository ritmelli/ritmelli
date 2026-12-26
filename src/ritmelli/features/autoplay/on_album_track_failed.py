from dataclasses import replace

from ritmelli.features.autoplay.ops.ask_album_tracks import next_album_lookups
from ritmelli.features.autoplay.ops.look_again import look_again
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.ops.tuning import FAILED_AGAIN_AFTER
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.clock.effects import Wait
from ritmelli.sources.effects import AlbumTrackFailed, Similar


@on(AlbumTrackFailed)
def album_lookup_failed(state: State, event: AlbumTrackFailed, /) -> Outcome[Result]:
    autoplay, asked = state[AutoplayState], event.of
    if any(each.hit.ref == asked.hit.ref for each in autoplay.failed_lookups):
        return Outcome(state)
    looking = tuple(each for each in autoplay.looking_up if each != asked.hit.ref)
    failed = (*autoplay.failed_lookups, Similar(asked.hit, asked.kind))
    kept = state.put(replace(autoplay, looking_up=looking, failed_lookups=failed))
    next_up = next_album_lookups(kept)
    looked = look_again(next_up.state)
    effects = (Wait(FAILED_AGAIN_AFTER), *next_up.effects, *looked.effects)
    return Outcome(looked.state, effects=effects, events=looked.events)
