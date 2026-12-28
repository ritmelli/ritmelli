from dataclasses import replace

from ritmelli.features.autoplay.ops.tempo_of import tempo_of
from ritmelli.features.library.ops.read_only import read_only
from ritmelli.features.library.state import DownloadAsked
from ritmelli.features.playback.ops.record_track import record_track
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.shelved import shelved
from ritmelli.features.queue.ops.track_video import track_video
from ritmelli.features.queue.ops.video_id import LINK_REFS
from ritmelli.features.queue.state import DeckAsked
from ritmelli.kernel import Event, State


def tagged_link(state: State, track: Track, tag: str | None, /) -> Track:
    if not tag or not track.ref.startswith(LINK_REFS):
        return track
    video = tag.removeprefix("youtube:")
    return replace(track, video=video, tempo=tempo_of(state, tag))


def play_video(state: State, video: Track, /) -> tuple[Event, ...]:
    record = shelved(state, video.ref.removeprefix("youtube:"))
    if record is not None:
        return (DeckAsked(record_track(state, record), 0.0, False),)
    tempo = None if video.ref.startswith(LINK_REFS) else tempo_of(state, video.ref)
    track = replace(video, tempo=tempo, video=track_video(state, video.ref))
    asked = DeckAsked(track, 0.0, False)
    if read_only(state):
        return (asked,)
    return asked, DownloadAsked(video.ref, video.title)
