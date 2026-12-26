import math

from ritmelli import diagnostics
from ritmelli.health.rule import Look, Rule, Wrong
from ritmelli.kernel import Constant

LOOK_S = Constant(1.0, "s", why="The shortest wait of a rule is a few seconds.")
LATE_S = Constant(
    5.0, "s", why="A look this late means the PC slept, and a wait counts time awake."
)
QUIET_S = Constant(
    60.0, "s", why="A wait that comes and goes would fill the journal with its lines."
)


class Episode:
    """Tells what one rule finds. A wait is told once it lasts `after` seconds, and
    again with `over` when it ends. The next one, also of something else, is told only
    QUIET_S after the last one told ended, and never when it ends before that. A look
    more than LATE_S late ends a wait at the look before it, and the wait starts over. A
    rule with no wait tells each `of` once each time it comes, and nothing when it ends,
    however late a look is. `counted` has the `once` of each time that counts in this
    run of the app, of all the rules in the file of this one. With none given, the rule
    counts by itself. The line that says a wait ended is never worth a report."""

    def __init__(self, rule: Rule, counted: list[object] | None = None, /) -> None:
        self._rule = rule
        self._counted = list[object]() if counted is None else counted
        self._began: tuple[object, float] | None = None
        self._told = False
        self._quiet_until = -math.inf

    def see(self, now: Look, before: Look, /) -> None:
        code, after, check, _ = self._rule
        wrong = check(now, before)
        slept = after and now.at - before.at > LOOK_S + LATE_S
        if self._began and (slept or wrong is None or wrong.of != self._began[0]):
            ended = (before if slept else now).at
            if self._told and after:
                lasted = ended - self._began[1]
                self._quiet_until = ended + QUIET_S
                diagnostics.health(code, opens=False, over=True, lasted_seconds=lasted)
            self._began, self._told = None, False
        if wrong is None or self._told:
            return
        self._began = self._began or (wrong.of, now.at)
        if now.at < max(self._began[1] + after, self._quiet_until):
            return
        self._told = True
        over = {"over": False} if after else {}
        diagnostics.health(code, opens=self._opens(wrong), **over, **wrong.fields)

    def _opens(self, wrong: Wrong, /) -> bool:
        if wrong.alone:
            return bool(self._rule.opens)
        again = wrong.once is not None and wrong.once in self._counted
        if again or not wrong.counts:
            return False
        self._counted.append(wrong.once)
        return 0 < self._rule.opens <= len(self._counted)
