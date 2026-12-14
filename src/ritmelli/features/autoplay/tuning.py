import math

from ritmelli.kernel import Constant

MEASURE_AFTER = Constant(
    31.0,
    "s",
    why="v0.7.0 measured a tempo 30 s after a new track on the deck. One second more"
    " lets the listen of the library, which starts with the same track, ask first for"
    " a record of the shelf on the deck: two timers of the same length fire in either"
    " order on Windows. A pause or a seek in the first seconds of the record moves its"
    " listen later, and then the autoplay asks first. Skipping from track to track"
    " measures nothing.",
)
REACH = Constant(
    math.log2(1.05 * 1.02),
    "octaves",
    why="How far the start of a similar track may sit from the end of the track before"
    " it and still count as on the beat: the next track stretched up to 5% and the"
    " outgoing track changed up to 2%, 7.1% above and about 6.6% below, as in v0.7.0."
    " The transition goes slightly further on both sides (to about 7.4% above and"
    " 6.7% below); one symmetric reach serves both.",
)
SAME_ARTIST = Constant(
    10.0,
    "cost",
    why="Above any cost of a tempo, which stays under 4: a similar track of the"
    " artist of the track before it goes next only when no other one is left, as in"
    " v0.7.0.",
)
AT_END = Constant(5, "entries", why="As many as v0.7.0 keeps at the end of the queue.")
NEXT_HOUR = Constant(
    3600.0,
    "s",
    why="The order by tempo picks among the next hour of the list the search found, the"
    " tracks most like the one it searched for, and among at least the room left at"
    " the end of the queue, as v0.7.0 did.",
)
SIMILAR_AGAIN_AFTER = Constant(
    60.0,
    "s",
    why="A search for similar tracks that failed is asked again after this, as v0.7.0"
    " did. Sooner, a source that stays down is asked in a loop; later, the queue stays"
    " short of similar tracks for longer.",
)
ALBUM_LOOKUPS_AT_ONCE = Constant(
    5,
    "lookups",
    why="5 children at once answer about as fast as 1; 17 take 4 times as long.",
)
