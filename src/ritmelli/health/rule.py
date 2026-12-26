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
    It is never told. `fields` are, so they hold only numbers."""

    of: object
    fields: Mapping[str, float]


type Check = Callable[[Look, Look], Wrong | None]


class Rule(NamedTuple):
    code: LiteralString
    after: float
    check: Check


rules: list[Rule] = []


def rule(code: LiteralString, /, *, after: float) -> Callable[[Check], Check]:
    def mark(check: Check) -> Check:
        rules.append(Rule(code, after, check))
        return check

    return mark
