from dataclasses import replace

from ritmelli.features.playback.ops.stream_again import stream_again
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.transition.ops.find_next import find_next
from ritmelli.features.transition.ops.finding_entry import finding_entry
from ritmelli.features.transition.ops.given_up import given_up
from ritmelli.features.transition.ops.possible import possible
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import ResolveFailed
from ritmelli.sources.offline import offline


@on(ResolveFailed)
def resolve_failed(state: State, event: ResolveFailed, /) -> Outcome[Result]:
    transition, deck = state[TransitionState], state[PlaybackState]
    if transition.stage != "finding":
        return Outcome(state)
    if event.again and deck.starting:
        return Outcome(state.put(TransitionState()))
    reason = event.reason
    cancelled = reason == "no longer requested"
    pending = cancelled or event.again is not None
    entry = finding_entry(state, anywhere=not pending)
    if entry is None:
        qid = transition.qid if pending else None
        return Outcome(state.put(replace(transition, stage="due", qid=qid)))
    if entry.ref != event.of.ref:
        return Outcome(state)
    if event.of.similar:
        same = deck.track and deck.track.ref == event.of.on_air
        if not same or possible(state) is None:
            return Outcome(state.put(replace(transition, stage="idle", qid=None)))
        if cancelled or (event.again and deck.status != "playing"):
            return find_next(state, retry=True)
    if retry := stream_again(state, event):
        return retry
    pipe = reason.startswith(("[Errno 32] ", "[Errno 22] "))
    unanswered = reason.endswith(" source quit without an answer")
    dropped = pipe or offline(reason) or unanswered
    unmoved = event.of.similar and not dropped
    return given_up(state, "finding", again=dropped, unmoved=unmoved)
