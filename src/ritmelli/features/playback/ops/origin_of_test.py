from ritmelli.features.playback.ops.origin_of import origin_of
from ritmelli.features.playback.state import Track

LINK = "youtube:https://example.com/one"


def test_a_link_is_told_apart_from_a_youtube_video_and_from_the_shelf() -> None:
    refs = ("shelf:r1", "youtube:dQw4w9WgXcQ", LINK, "mock:one")
    origins = [origin_of(Track(ref, "One")) for ref in refs]
    assert origins == ["shelf", "youtube", "link", None]
