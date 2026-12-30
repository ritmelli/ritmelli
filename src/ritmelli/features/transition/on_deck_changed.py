from dataclasses import replace

from ritmelli.audio.effects import DropTransition
from ritmelli.features.autoplay.ops.ask_album_tracks import ask_album_tracks
from ritmelli.features.autoplay.ops.order_by_tempo import order_by_tempo
from ritmelli.features.playback.ops.positioned import positioned
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.transition.ops.possible import possible
from ritmelli.features.transition.ops.prepared import prepared
from ritmelli.features.transition.ops.song_of import song_of
from ritmelli.features.transition.ops.upcoming import wait_for_mark
from ritmelli.features.transition.state import (
    Armed,
    DeckChanged,
    PassedOver,
    TransitionState,
)
from ritmelli.kernel import Outcome, Result, State, on


def _passed(state: State, /) -> PassedOver | None:
    track, passed = state[PlaybackState].track, state[TransitionState].passed
    if track is None or passed is None:
        return None
    return passed if passed.song == song_of(state, track) else None


@on(DeckChanged)
def deck_changed(state: State, event: DeckChanged, /) -> Outcome[Result]:
    transition, on_air = state[TransitionState], positioned(state)
    done = None if event.moved else transition.done
    match transition:
        case TransitionState(stage="overlap", armed=Armed(entry=entry)) if (
            on_air is not None and on_air.ref == entry.ref
        ):
            return Outcome(state.put(replace(transition, done=done)))
        case _:
            pass
    drop = (DropTransition(),) if prepared(state) else ()
    off_air = transition.coming is not None and on_air is None
    armed = None if off_air else transition.armed
    left = TransitionState(done=done, armed=armed, passed=_passed(state))
    ordered = order_by_tempo(state.put(left))
    asked = ask_album_tracks(ordered)
    mark = possible(state)
    if mark is None:
        return Outcome(ordered.state, effects=drop, events=asked)
    ready = wait_for_mark(ordered.state, mark)
    return Outcome(ready.state, (*drop, *ready.effects), asked)
