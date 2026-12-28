from dataclasses import replace

from ritmelli.features.playback.ops.stream_again import stream_again
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.ops.find_next import find_next
from ritmelli.features.transition.ops.given_up import given_up
from ritmelli.features.transition.ops.possible import possible
from ritmelli.features.transition.ops.try_again import try_again
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import ResolveFailed
from ritmelli.sources.offline import offline


@on(ResolveFailed)
def resolve_failed(state: State, event: ResolveFailed, /) -> Outcome[Result]:
    items = state[QueueState].items
    transition = state[TransitionState]
    if not items or items[0].qid != transition.qid:
        return given_up(state, "finding")
    if transition.stage != "finding" or items[0].ref != event.of.ref:
        return Outcome(state)
    reason = event.reason
    if event.of.similar:
        deck = state[PlaybackState]
        same = deck.track and deck.track.ref == event.of.on_air
        if not same or possible(state) is None:
            return Outcome(state.put(replace(transition, stage="idle", qid=None)))
        if reason == "no longer requested":
            due = state.put(replace(transition, stage="due"))
            return find_next(due, retry=True, unmoved=True)
        if event.again and deck.status != "playing":
            due = state.put(replace(transition, stage="due"))
            return find_next(due, retry=True)
    if retry := stream_again(state, event):
        return retry
    pipe = reason.startswith(("[Errno 32] ", "[Errno 22] "))
    if pipe or offline(reason) or reason.endswith(" source quit without an answer"):
        return given_up(state, "finding", again=True)
    due = given_up(state, "finding").state
    return Outcome(due, effects=try_again(due, unmoved=True))
