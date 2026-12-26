from ritmelli.features.playback.state import Track


def origin_of(track: Track, /) -> str | None:
    source, _, target = track.ref.partition(":")
    if source not in ("shelf", "youtube"):
        return None
    return "link" if "://" in target else source
