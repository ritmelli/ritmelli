from ritmelli.features.playback.state import PlaybackState
from ritmelli.health.origin_fields import origin_fields
from ritmelli.health.rule import Look, Wrong
from ritmelli.kernel import Constant

NEAR_END_S = Constant(
    10.0,
    "s",
    why="Near the end of a track, the second it is at is nearly its length, which no"
    " record tells.",
)


def far_second(seconds: float, length: float | None, /) -> dict[str, float]:
    far = length is not None and length - seconds >= NEAR_END_S
    return {"at_seconds": seconds} if far else {}


def wrong_on_deck(now: Look, /) -> Wrong:
    """The deck and its sound disagree now. Another track, a seek, a pause and a resume
    each move the anchor, so the wait starts over after them. The second the sound is at
    is told only far from the end of its track: with no known length, or while the sound
    is still of the track before the one on the deck, it is left out."""
    deck, seconds = now.state[PlaybackState], now.meter.seconds
    fields = {**origin_fields(deck.track), "repeat": deck.repeat}
    length = None if deck.track is None or deck.starting else deck.track.duration
    return Wrong(deck.anchor, {**fields, **far_second(seconds, length)})
