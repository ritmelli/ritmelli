from ritmelli.features.autoplay.ops.tempo_of import tempo_of
from ritmelli.features.library.state import Record
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.track_video import track_video
from ritmelli.kernel import State


def record_track(state: State, record: Record, /) -> Track:
    ref = f"shelf:{record.id}"
    tempo = tempo_of(state, ref)
    video = track_video(state, ref)
    return Track(
        ref,
        record.title,
        record.duration,
        record.channel,
        record.thumb,
        tempo,
        video,
        from_youtube=record.from_youtube,
    )
