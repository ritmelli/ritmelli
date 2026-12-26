from dataclasses import replace

from ritmelli.features.library.ops.read_only import read_only
from ritmelli.features.library.ops.to_confirm import to_confirm
from ritmelli.features.library.state import LibraryState
from ritmelli.features.library.tuning import CHANNEL_STEP
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.sources.effects import FindChannel

PREPARING = ("finding", "planning")


def _held(state: State, /) -> bool:
    deck, stage = state[PlaybackState], state[TransitionState].stage
    music_first = deck.starting or deck.status == "loading" or stage in PREPARING
    return music_first or state[LibraryState].youtube_down or read_only(state)


def _next(state: State, /) -> str | None:
    library = state[LibraryState]
    unsure = {f"shelf:{each.id}": to_confirm(each) for each in library.shelf}
    songs = (state[PlaybackState].track, *state[QueueState].items)
    refs = (unsure.get(each.ref) for each in songs if each)
    done = {None, *library.channels_asked}
    return next((ref for ref in refs if ref not in done), None)


def ask_channel(state: State, /) -> Outcome[Result]:
    wait = Wait(CHANNEL_STEP, lane="library.channels")
    ref = None if _held(state) else _next(state)
    if ref is None:
        return Outcome(state, effects=(wait,))
    library = state[LibraryState]
    asked = replace(library, channels_asked=(*library.channels_asked, ref))
    return Outcome(state.put(asked), effects=(FindChannel(ref), wait))
