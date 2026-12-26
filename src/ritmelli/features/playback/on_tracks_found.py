from ritmelli.features.playback.ops.play_video import play_video
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.from_youtube import from_youtube
from ritmelli.features.queue.ops.too_long import too_long
from ritmelli.kernel import Outcome, Rejected, Result, State, on
from ritmelli.sources.effects import TracksFound


@on(TracksFound)
def tracks_found(state: State, event: TracksFound, /) -> Outcome[Result]:
    if not event.hits:
        return Outcome(state, rejected=Rejected("playback.not_found"))
    hit = event.hits[0]
    if too_long(hit.duration):
        return Outcome(state, rejected=Rejected("playback.too_long"))
    video = Track(
        hit.ref,
        hit.title,
        hit.duration,
        hit.channel,
        hit.thumb,
        from_youtube=from_youtube(hit.ref),
    )
    return Outcome(state, events=play_video(state, video))
