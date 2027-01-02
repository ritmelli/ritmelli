from dataclasses import replace

from ritmelli.audio.effects import PREPARED, DeckFailed
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.keep_trying import back_to_wait
from ritmelli.features.queue.ops.no_retries import no_retries
from ritmelli.features.queue.ops.retire import VIDEO_KEY
from ritmelli.features.queue.ops.stream_failed import saving, stream_failed
from ritmelli.features.queue.ops.stream_instead import stream_instead
from ritmelli.features.queue.ops.video_of import ref_by_video
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import Resolve


def _backup(state: State, event: DeckFailed, /) -> Resolve | None:
    """The temporary download that takes the place of a stream with no audio. Attempt 1
    of a requested song plays its growing file. From the middle of the song, or once
    that file, the only stream that is not http, gave nothing, attempt 2 waits for the
    whole one and still says why the stream failed. A recommendation always asks with
    attempt 1. A live video has no duration, and its download would be refused."""
    deck = state[PlaybackState]
    track = deck.track
    if track is None or not track.ref.startswith("youtube:") or not event.of.streaming:
        return None
    backup = Resolve(track.ref, stream_error=event.reason, lane="deck.load")
    if track.similar:
        return replace(backup, similar=True)
    video = ref_by_video(track.ref, track.video)
    ends = track.duration and VIDEO_KEY.fullmatch(video)
    if not ends or saving(state, track.ref):
        return None
    if not event.of.stream.startswith("http"):
        [sent] = deck.backup
        return replace(sent, attempt=2)
    return replace(backup, ref=video, attempt=2 if event.of.start else 1)


@on(DeckFailed)
def deck_failed(state: State, event: DeckFailed, /) -> Outcome[Result]:
    if event.of.stream == PREPARED and (cut := state[QueueState].waiting):
        return back_to_wait(state, cut, event.reason)
    if backup := _backup(state, event):
        waiting = replace(state[PlaybackState], load_sent=False, backup=(backup,))
        return Outcome(state.put(waiting), reply_on=backup)
    failed = stream_instead(state) or stream_failed(state, event.reason, None)
    again = state[QueueState].retrying or ""
    if failed.rejected and again.startswith("shelf:") and not event.of.streaming:
        deck = state[PlaybackState]
        over = replace(deck, status="ended", starting=False, load_sent=False)
        return Outcome(no_retries(state.put(over)), events=failed.events)
    return failed
