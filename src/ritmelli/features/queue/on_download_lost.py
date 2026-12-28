from ritmelli.audio.effects import StopDeck
from ritmelli.features.library.ops.left_to_file import left_to_file
from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.stream_failed import stream_failed
from ritmelli.features.queue.ops.video_id import same_video
from ritmelli.features.queue.state import DownloadLost
from ritmelli.kernel import Outcome, Result, State, on


@on(DownloadLost)
def download_lost(state: State, event: DownloadLost, /) -> Outcome[Result]:
    waiting = left_to_file(state, event.ref)
    match state[PlaybackState]:
        case PlaybackState(track=Track(ref), starting=True) if waiting and same_video(
            ref, event.ref
        ):
            failed = stream_failed(errored(state, None), event.reason, None)
            stop = StopDeck(lane="deck.load")
            sent = failed.effects
            effects = sent if stop in sent else (stop, *sent)
            return Outcome(failed.state, effects=effects, events=failed.events)
        case _:
            return Outcome(state)
