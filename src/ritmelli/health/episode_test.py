import math
from itertools import pairwise
from pathlib import Path

from ritmelli.audio.mock import meter
from ritmelli.diagnostics.calls import Record
from ritmelli.diagnostics.calls_test import Told
from ritmelli.health.episode import LATE_S, LOOK_S, Episode
from ritmelli.health.rule import Check, Look, Rule, Wrong, rules
from ritmelli.kernel import State


def look(at: float, state: State, /) -> Look:
    return Look(at, state, meter(0, 0.0), Path(), None)


def episode_of(check: Check, /) -> Episode:
    [found] = [each for each in rules if each.check is check]
    return Episode(found, [])


def watch(recorded: Told, after: float, seconds: str, /, opens: int = 0) -> list[float]:
    """One look a second. A letter is what is wrong at that second, a capital one does
    not count, a digit counts once, and a dot is nothing. Gives the second of each line
    told."""

    def check(now: Look, before: Look, /) -> Wrong | None:
        of = seconds[int(now.at)]
        wrong = Wrong(of, {"now": now.at, "before": before.at})
        if of.isupper():
            return wrong._replace(counts=False)
        if of.isdigit():
            return wrong._replace(once=of)
        return None if of == "." else wrong

    episode = Episode(Rule("deck.odd", after, check, opens), [])
    looks = [look(float(second), State()) for second in range(len(seconds))]
    told_at: list[float] = []
    for before, now in pairwise(looks):
        episode.see(now, before)
        told_at += [now.at] * (len(recorded) - len(told_at))
    return told_at


def test_a_wait_is_told_when_it_is_due_and_when_it_is_over(recorded: Told) -> None:
    watch(recorded, 3.0, "...aaa..aaaaa..")
    told = [(each["kind"], each["code"], each["opens"]) for each in recorded]
    assert told == [("health", "deck.odd", False)] * 2
    assert [each["numbers"] for each in recorded] == [
        {"over": False, "now": 11.0, "before": 10.0},
        {"over": True, "lasted_seconds": 5.0},
    ]


def test_the_wait_starts_over_when_something_else_is_wrong(recorded: Told) -> None:
    watch(recorded, 3.0, ".aabbbbbc")
    assert [each["numbers"] for each in recorded] == [
        {"over": False, "now": 6.0, "before": 5.0},
        {"over": True, "lasted_seconds": 5.0},
    ]


def test_a_rule_with_no_wait_tells_each_one_once_and_no_end(recorded: Told) -> None:
    watch(recorded, 0.0, ".aab.b")
    assert [each["numbers"] for each in recorded] == [
        {"now": 1.0, "before": 0.0},
        {"now": 3.0, "before": 2.0},
        {"now": 5.0, "before": 4.0},
    ]


def test_a_wait_that_comes_and_goes_is_told_once_in_a_while(recorded: Told) -> None:
    told_at = watch(recorded, 2.0, ("." + "a" * 70 + "bbbb." + "c" * 57) * 2)
    assert told_at == [3, 71, 131, 133, 193, 204, 264]
    over = [each["numbers"]["over"] for each in recorded]
    assert over == [False, True, False, True, False, True, False]
    thirds = zip(told_at, told_at[2:], strict=False)
    assert all(third - first >= 60 for first, third in thirds)


def always(
    recorded: Told, after: float, *ats: float, until: float = math.inf
) -> list[Record]:
    """The same thing is wrong at each look before `until`, and nothing from then on.
    Gives the numbers of each line told."""

    def check(now: Look, _before: Look, /) -> Wrong | None:
        return Wrong("a", {"now": now.at}) if now.at < until else None

    recorded.clear()
    episode = Episode(Rule("deck.odd", after, check, 0), [])
    looks = [look(at, State()) for at in ats]
    for before, now in pairwise([looks[0], *looks]):
        episode.see(now, before)
    return [each["numbers"] for each in recorded]


def test_a_night_asleep_is_no_part_of_a_wait_and_starts_it_over(recorded: Told) -> None:
    night, late, froze = 8 * 3600.0, LOOK_S + LATE_S, 3 * LATE_S
    told = [{"over": False, "now": LATE_S}, {"over": True, "lasted_seconds": LATE_S}]
    last = {"over": False, "now": night + LATE_S}
    assert always(recorded, LATE_S, 0.0, LATE_S, night, night + LATE_S) == [*told, last]
    assert always(recorded, LATE_S, 0.0, LATE_S, night, until=night) == told
    assert always(recorded, LATE_S, 0.0, LATE_S, froze, froze + LATE_S) == told
    assert always(recorded, late, 0.0, late) == [{"over": False, "now": late}]
    assert always(recorded, 7.0, 0.0, 7.0, night) == []


def test_a_night_asleep_does_not_tell_again_what_has_no_wait(recorded: Told) -> None:
    assert always(recorded, 0.0, 0.0, 1.0, 8 * 3600.0) == [{"now": 0.0}]
