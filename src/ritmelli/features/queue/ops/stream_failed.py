from dataclasses import replace

from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.ops.started import NowPlaying
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.no_retries import no_retries
from ritmelli.features.queue.ops.play_failed import play_failed
from ritmelli.features.queue.ops.retire import retire
from ritmelli.features.queue.ops.went_on import went_on
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Message, Outcome, Result, State


def stream_failed(
    state: State, reason: str, waiting: Message | None, /
) -> Outcome[Result]:
    retrying = state[QueueState].retrying is not None
    paused = state[PlaybackState].status == "paused"
    went = went_on(state) if retrying and not paused else None
    if went is not None:
        return went
    downloads = state[LibraryState].downloads
    running = {each.id for each in downloads if each.status == "running"}
    match state[PlaybackState]:
        case PlaybackState(Track(ref, title) as track) as deck if ref in running:
            if track.similar:
                jobs = tuple(
                    replace(job, play=True) if job.id == ref else job
                    for job in downloads
                )
                state = state.put(replace(state[LibraryState], downloads=jobs))
            cleared = state.put(replace(deck, load_sent=False))
            return Outcome(errored(cleared, waiting), result=NowPlaying(ref, title))
        case PlaybackState(track=Track(similar=True), status="loading") if not retrying:
            if advanced := went_on(state):
                queue = replace(
                    advanced.state[QueueState], history=state[QueueState].history
                )
                refused = play_failed(state, "queue.play_failed", detail=reason)
                return replace(
                    advanced, state=advanced.state.put(queue), rejected=refused.rejected
                )
        case _:
            if retrying:
                state, _ = retire(state)
                state = no_retries(state)
    return play_failed(state, "queue.play_failed", detail=reason)
