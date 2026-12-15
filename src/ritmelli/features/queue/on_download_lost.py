from ritmelli.audio.effects import StopDeck
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.stream_failed import stream_failed
from ritmelli.features.queue.state import DownloadLost
from ritmelli.kernel import Outcome, Result, State, on


@on(DownloadLost)
def download_lost(state: State, event: DownloadLost, /) -> Outcome[Result]:
    match state[PlaybackState]:
        case PlaybackState(track=Track(similar=True), error=error) if (
            error is None or error.key != "queue.stream_refused"
        ) and any(
            job.id == event.ref and not job.play
            for job in state[LibraryState].downloads
        ):
            return Outcome(state)
        case PlaybackState(track=Track(ref), starting=True, load_sent=False) if (
            ref == event.ref
        ):
            failed = stream_failed(errored(state, None), event.reason, None)
            stop = StopDeck(lane="deck.load")
            effects = (stop, *failed.effects)
            return Outcome(failed.state, effects=effects, events=failed.events)
        case _:
            return Outcome(state)
