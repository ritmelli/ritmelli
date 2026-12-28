from dataclasses import replace

from ritmelli.features.playback.ops.stream_again import stream_again
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.transition.ops.find_next import find_next
from ritmelli.features.transition.ops.finding_entry import finding_entry
from ritmelli.features.transition.ops.given_up import given_up
from ritmelli.features.transition.ops.possible import possible
from ritmelli.features.transition.ops.try_again import try_again
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import ResolveFailed
from ritmelli.sources.offline import offline


def _retry_later(state: State, /, unmoved: bool) -> Outcome[Result]:
    transition = state[TransitionState]
    waits = try_again(state, unmoved=unmoved)
    burst = "asked" if waits else "changed"
    due = state.put(replace(transition, stage="due", burst=burst))
    return Outcome(due, effects=waits)


def _failed_at_front(
    state: State, event: ResolveFailed, deck: PlaybackState, /
) -> Outcome[Result]:
    reason = event.reason
    if event.of.similar:
        same = deck.track and deck.track.ref == event.of.on_air
        if not same or possible(state) is None:
            idle = replace(state[TransitionState], stage="idle", qid=None)
            return Outcome(state.put(idle))
        if reason == "no longer requested" or (
            event.again and deck.status != "playing"
        ):
            return find_next(state, retry=True)
    if retry := stream_again(state, event):
        return retry
    pipe = reason.startswith(("[Errno 32] ", "[Errno 22] "))
    dropped = (
        pipe or offline(reason) or reason.endswith(" source quit without an answer")
    )
    if not event.of.similar:
        return given_up(state, "finding", again=dropped)
    return _retry_later(state, unmoved=not dropped)


@on(ResolveFailed)
def resolve_failed(state: State, event: ResolveFailed, /) -> Outcome[Result]:
    transition = state[TransitionState]
    deck = state[PlaybackState]
    if event.again and deck.starting:
        return Outcome(state.put(TransitionState()))
    if transition.stage != "finding":
        return Outcome(state)
    entry = finding_entry(state)
    if entry is None:
        if event.reason == "no longer requested":
            return Outcome(state.put(replace(transition, stage="due")))
        return given_up(state, "finding")
    if entry.ref != event.of.ref:
        return Outcome(state)
    return _failed_at_front(state, event, deck)
