from ritmelli.features.playback.state import Track
from ritmelli.features.queue.state import Entry


def entry_of(track: Track, /) -> Entry:
    return Entry(
        "",
        track.ref,
        track.title,
        track.duration,
        track.channel,
        track.thumb,
        similar=track.similar,
        tempo=track.tempo,
        video=track.video,
        seed_title=track.seed_title,
        from_youtube=track.from_youtube,
    )
