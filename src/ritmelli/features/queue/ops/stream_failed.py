from dataclasses import replace

from ritmelli.features.autoplay.state import AutoplayState, SimilarAsked
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.ops.load import using_save
from ritmelli.features.playback.ops.started import NowPlaying
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.failed_in_a_row import failed_in_a_row
from ritmelli.features.queue.ops.keep_trying import keep_trying
from ritmelli.features.queue.ops.no_retries import ends_internet_wait, no_retries
from ritmelli.features.queue.ops.play_failed import play_failed
from ritmelli.features.queue.ops.retire import retire
from ritmelli.features.queue.ops.went_on import went_on
from ritmelli.features.queue.state import QueueState
from ritmelli.features.queue.tuning import FAILURES_BEFORE_WAIT, NEXT_TRY_AFTER
from ritmelli.kernel import Message, Outcome, Rejected, Result, State
from ritmelli.ports.clock.effects import Wait


def saving(state: State, ref: str, /) -> bool:
    downloads = state[LibraryState].downloads
    return any(each.id == ref and each.status == "running" for each in downloads)


def stream_failed(
    state: State, reason: str, waiting: Message | None, /
) -> Outcome[Result]:
    if tried := keep_trying(state, reason):
        gave_up = tried.rejected and state[PlaybackState].status == "loading"
        return _later(tried) if gave_up and state[AutoplayState].on else tried
    state = ends_internet_wait(state)
    retrying = state[QueueState].retrying is not None
    paused = state[PlaybackState].status == "paused"
    went = went_on(state) if retrying and not paused else None
    if went is not None:
        return went
    match state[PlaybackState]:
        case PlaybackState(Track(ref, title) as track) as deck if saving(state, ref):
            state = using_save(state, track, True)
            cleared = state.put(replace(deck, load_sent=False, backup=()))
            if deck.backup:
                return Outcome(cleared, rejected=Rejected("kernel.superseded"))
            return Outcome(errored(cleared, waiting), result=NowPlaying(ref, title))
        case PlaybackState(track=Track(similar=True), status="loading") if not retrying:
            return _similar_failed(state, reason)
        case _:
            if retrying:
                state, _ = retire(state)
                state = no_retries(state)
    return play_failed(state, "queue.play_failed", detail=reason)


def _similar_failed(state: State, reason: str, /) -> Outcome[Result]:
    history = state[QueueState].history
    retired, _ = retire(state)
    left = retired.put(replace(retired[QueueState], history=history))
    refused = play_failed(left, "queue.play_failed", detail=reason)
    few = failed_in_a_row(left) < FAILURES_BEFORE_WAIT
    if few and (advanced := went_on(state)):
        queue = replace(advanced.state[QueueState], history=history)
        return replace(
            advanced, state=advanced.state.put(queue), rejected=refused.rejected
        )
    return _later(refused)


def _later(refused: Outcome[Result], /) -> Outcome[Result]:
    again = Wait(NEXT_TRY_AFTER, lane="queue.again")
    return replace(
        refused,
        effects=(*refused.effects, again),
        events=(*refused.events, SimilarAsked()),
    )
