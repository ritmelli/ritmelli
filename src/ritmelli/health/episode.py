import math

from ritmelli import diagnostics
from ritmelli.health.rule import Look, Rule
from ritmelli.kernel import Constant

QUIET_S = Constant(
    60.0, "s", why="A wait that comes and goes would fill the journal with its lines."
)


class Episode:
    """Tells what one rule finds. A wait is told once it lasts `after` seconds, and
    again with `over` when it ends. The next one, also of something else, is told only
    QUIET_S after the last was, and never when it ends before that. A rule with no wait
    tells each `of` once each time it comes, and nothing when it ends."""

    def __init__(self, rule: Rule, /) -> None:
        self._rule = rule
        self._began: tuple[object, float] | None = None
        self._told = False
        self._quiet_until = -math.inf

    def see(self, now: Look, before: Look, /) -> None:
        code, after, check = self._rule
        wrong = check(now, before)
        if self._began and (wrong is None or wrong.of != self._began[0]):
            lasted = now.at - self._began[1]
            if self._told and after:
                diagnostics.health(code, opens=False, over=True, lasted_seconds=lasted)
            self._began, self._told = None, False
        if wrong is None or self._told:
            return
        self._began = self._began or (wrong.of, now.at)
        if now.at < max(self._began[1] + after, self._quiet_until):
            return
        self._told = True
        over = {"over": False} if after else {}
        if after:
            self._quiet_until = now.at + QUIET_S
        diagnostics.health(code, opens=False, **over, **wrong.fields)
