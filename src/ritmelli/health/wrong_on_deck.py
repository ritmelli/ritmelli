from ritmelli.features.playback.state import PlaybackState
from ritmelli.health.origin_fields import origin_fields
from ritmelli.health.rule import Look, Wrong
from ritmelli.kernel import Constant

NEAR_END_S = Constant(
    10.0,
    "s",
    why="A report tells a second in steps of 10 s: less than a step from the end, it"
    " could give the length of the track, which no record tells.",
)


def wrong_on_deck(now: Look, /) -> Wrong:
    """The deck and its sound disagree now. Another track, a seek, a pause and a resume
    each move the anchor, so the wait starts over after them. The second the sound is at
    is told only far from the end of its track: with no known length, or while the sound
    is still of the track before the one on the deck, it is left out."""
    deck, seconds = now.state[PlaybackState], now.meter.seconds
    fields = {**origin_fields(deck.track), "repeat": deck.repeat}
    length = None if deck.track is None or deck.starting else deck.track.duration
    if length is not None and length - seconds >= NEAR_END_S:
        fields["at_seconds"] = seconds
    return Wrong(deck.anchor, fields)
