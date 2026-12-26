from ritmelli.features.playback.ops.origin_of import origin_of
from ritmelli.features.playback.state import PlaybackState
from ritmelli.health.rule import Look, Wrong


def wrong_on_deck(now: Look, /) -> Wrong:
    """The deck and its sound disagree now. Another track, a seek, a pause and a resume
    each move the anchor, so the wait starts over after them."""
    deck = now.state[PlaybackState]
    origin = None if deck.track is None else origin_of(deck.track)
    fields = {
        "shelf": origin == "shelf",
        "youtube": origin == "youtube",
        "at_seconds": now.meter.seconds,
        "repeat": deck.repeat,
    }
    return Wrong(deck.anchor, fields)
