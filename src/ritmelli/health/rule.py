"""A health rule is one function in a file of `rules/`. It compares the app now with the
look before, says what is wrong or gives None, and changes nothing."""

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import LiteralString, NamedTuple

from ritmelli.audio.core.meters import Meter
from ritmelli.health.ends import DeckEnd, DeckHandover
from ritmelli.kernel import State


class Look(NamedTuple):
    """`end` is a deck end or a handover that no look before had. Each look takes one at
    most."""

    at: float
    state: State
    meter: Meter
    data_folder: Path
    end: DeckEnd | DeckHandover | None


class Wrong(NamedTuple):
    """`of` is what is wrong, such as one track: when it changes, the wait starts over.
    `fields` are told, so they hold only numbers. With `counts` false this time is not
    worth a report, and is no step towards one that is. With `once`, such as a song, the
    same is true of each time after the first with an equal one. With `alone` this time
    is worth a report whatever the count, if its rule ever is, and is no step either.
    Neither `of` nor `once` is ever told."""

    of: object
    fields: Mapping[str, float]
    counts: bool = True
    once: object = None
    alone: bool = False


type Check = Callable[[Look, Look], Wrong | None]


class Rule(NamedTuple):
    """`opens` is the time, in one run of the app, from which each one told is worth a
    report: 1 is the first, and 0 is never. The rules of one file share the count, and
    what they count only once."""

    code: LiteralString
    after: float
    check: Check
    opens: int


rules: list[Rule] = []


def rule(
    code: LiteralString, /, *, after: float, opens: int = 0
) -> Callable[[Check], Check]:
    def mark(check: Check) -> Check:
        rules.append(Rule(code, after, check, opens))
        return check

    return mark
