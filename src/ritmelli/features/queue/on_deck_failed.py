from dataclasses import replace

from ritmelli.audio.effects import DeckFailed
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.retire import VIDEO_KEY
from ritmelli.features.queue.ops.stream_failed import saves_the_deck, stream_failed
from ritmelli.features.queue.ops.video_of import ref_by_video
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.sources.effects import Resolve


def _backup(state: State, event: DeckFailed, /) -> Resolve | None:
    """The temporary download that takes the place of a stream with no audio. Attempt 1
    plays its growing file. From the middle of a song, or once that file, the only
    stream that is not http, gave nothing, attempt 2 waits for the whole one. A live
    video, which has no duration, would download forever."""
    track = state[PlaybackState].track
    if track is None or not track.ref.startswith("youtube:") or not event.of.streaming:
        return None
    backup = Resolve(track.ref, stream_error=event.reason, lane="deck.load")
    if track.similar:
        return replace(backup, similar=True)
    video = ref_by_video(track.ref, track.video)
    ends = track.duration and VIDEO_KEY.fullmatch(video)
    if not ends or saves_the_deck(state):
        return None
    from_the_start = event.of.stream.startswith("http") and not event.of.start
    return replace(backup, ref=video, attempt=1 if from_the_start else 2)


@on(DeckFailed)
def deck_failed(state: State, event: DeckFailed, /) -> Outcome[Result]:
    if backup := _backup(state, event):
        waiting = replace(state[PlaybackState], load_sent=False)
        return Outcome(state.put(waiting), reply_on=backup)
    return stream_failed(state, event.reason, None)
