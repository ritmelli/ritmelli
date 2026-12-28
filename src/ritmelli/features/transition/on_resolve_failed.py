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
    due = state.put(replace(transition, stage="due", qid=transition.qid, burst=burst))
    return Outcome(due, effects=waits)


def _similar_failure(
    state: State, event: ResolveFailed, transition: TransitionState, deck: PlaybackState
) -> Outcome[Result] | None:
    same = deck.track and deck.track.ref == event.of.on_air
    if not same or possible(state) is None:
        return Outcome(
            state.put(replace(transition, stage="idle", qid=None, burst=None))
        )
    if event.reason == "no longer requested":
        return find_next(state, retry=True)
    if event.again and deck.status != "playing":
        return find_next(state, retry=True)
    return None


def _failed_without_stream(
    state: State, event: ResolveFailed, reason: str, /
) -> Outcome[Result]:
    pipe = reason.startswith(("[Errno 32] ", "[Errno 22] "))
    if pipe or offline(reason) or reason.endswith(" source quit without an answer"):
        if event.of.similar:
            return _retry_later(state, unmoved=False)
        return given_up(state, "finding", again=True)
    if not event.of.similar:
        return given_up(state, "finding")
    return _retry_later(state, unmoved=True)


@on(ResolveFailed)
def resolve_failed(state: State, event: ResolveFailed, /) -> Outcome[Result]:
    transition = state[TransitionState]
    deck = state[PlaybackState]
    if event.again and deck.starting:
        return Outcome(state.put(TransitionState()))
    entry = finding_entry(state)
    if entry is None and transition.stage != "finding":
        return Outcome(state)
    if entry is None:
        if event.reason == "no longer requested":
            return Outcome(state.put(replace(transition, stage="due", burst=None)))
        return given_up(state, "finding")
    if entry.ref != event.of.ref:
        return Outcome(state)
    reason = event.reason
    if (
        event.of.similar
        and (similar := _similar_failure(state, event, transition, deck)) is not None
    ):
        return similar
    if retry := stream_again(state, event):
        return retry
    return _failed_without_stream(state, event, reason)
