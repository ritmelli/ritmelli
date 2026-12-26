from ritmelli.features.playback.ops.origin_of import origin_of
from ritmelli.features.playback.state import Track


def origin_fields(track: Track | None, /) -> dict[str, float]:
    origin = None if track is None else origin_of(track)
    return {"shelf": origin == "shelf", "youtube": origin == "youtube"}
