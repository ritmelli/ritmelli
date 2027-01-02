from dataclasses import replace

from ritmelli.features.autoplay.ops.ask_album_tracks import ask_album_tracks
from ritmelli.features.autoplay.ops.order_by_tempo import order_by_tempo
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.ops.find_next import find_next
from ritmelli.features.transition.ops.try_again import try_again
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State
from ritmelli.ports.clock.effects import Wait


def given_up(
    state: State, stage: str, /, waits: tuple[Wait, ...] = ()
) -> Outcome[Result]:
    transition = state[TransitionState]
    if transition.stage != stage:
        return Outcome(state)

    def failed_first(now: State) -> bool:
        return [e.qid for e in now[QueueState].items[:1]] == [transition.qid]

    ordered = order_by_tempo(state.put(replace(transition, stage="due", qid=None)))
    left = Outcome[Result](ordered.state)
    if failed_first(state):
        stays = failed_first(left.state)
        left = replace(left, effects=waits) if stays else _took_its_place(left.state)
    return replace(left, events=ask_album_tracks(ordered))


def _took_its_place(state: State, /) -> Outcome[Result]:
    transition = state[TransitionState]
    if transition.burst is not None or state[PlaybackState].starting:
        return Outcome(state, effects=try_again(state))
    return find_next(state.put(replace(transition, burst="asked")))
