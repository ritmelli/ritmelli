"""How often a session may send a command. The child counts it on this PC, because it
does not trust the relay to hold back."""

from collections.abc import Callable, Mapping
from math import floor

from ritmelli.kernel import Constant

COMMANDS_PER_SECOND = Constant(10, "commands", why="Many people drag one volume.")
COMMAND_BURST = Constant(40, "commands", why="A few drags may start together.")
REQUESTS_PER_MINUTE = Constant(
    4, "requests", why="YouTube refused most audio addresses asked 8 to 12 s apart."
)
REQUEST_BURST = Constant(6, "requests", why="A group asks for its first songs at once.")
SONG_CHANGES_PER_MINUTE = Constant(
    10, "changes", why="It can ask YouTube for an audio address, even when skipped."
)
SONG_CHANGE_BURST = Constant(5, "changes", why="A person skips a few in a row.")
SLACK = Constant(
    1e-6, "credits", why="A float step must not refuse a command at its exact time."
)
MINUTE = 60
SONG_CHANGES = ("skip", "previous", "play", "play_queued", "resume")
OWN = {"request": "request", **dict.fromkeys(SONG_CHANGES, "change")}
BURSTS = {"any": COMMAND_BURST, "request": REQUEST_BURST, "change": SONG_CHANGE_BURST}
PER_SECOND = {
    "any": COMMANDS_PER_SECOND,
    "request": REQUESTS_PER_MINUTE / MINUTE,
    "change": SONG_CHANGES_PER_MINUTE / MINUTE,
}


class Pace:
    """Every command spends a credit of one count, and a request or a song change also
    one of its own. A count starts with its burst, and credits come back with time."""

    def __init__(self, now: Callable[[], float]) -> None:
        self._now, self._at = now, now()
        self._left: Mapping[str, float] = BURSTS

    def allows(self, name: str) -> bool:
        """A refusal keeps nothing, so asking too early never puts off a credit."""
        now = self._now()
        left = self._refilled(now)
        spent = {"any", OWN.get(name, "any")}
        passes = all(floor(left[count] + SLACK) >= 1 for count in spent)
        if passes:
            self._left = {count: left[count] - (count in spent) for count in left}
            self._at = now
        return passes

    def _refilled(self, now: float) -> Mapping[str, float]:
        """A clock that went back does not say how long it was: each count is full."""
        if now < self._at:
            return BURSTS
        gone = now - self._at
        return {
            count: min(burst, self._left[count] + gone * PER_SECOND[count])
            for count, burst in BURSTS.items()
        }
