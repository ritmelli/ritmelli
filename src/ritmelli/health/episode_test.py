from itertools import pairwise
from pathlib import Path

from ritmelli.audio.mock import meter
from ritmelli.diagnostics.calls_test import Told
from ritmelli.health.episode import Episode
from ritmelli.health.rule import Look, Rule, Wrong
from ritmelli.kernel import State


def look(at: float, state: State, /) -> Look:
    return Look(at, state, meter(0, 0.0), Path())


def watch(after: float, seconds: str, /) -> None:
    """One look a second. A letter is what is wrong at that second, a dot is nothing."""

    def check(now: Look, before: Look, /) -> Wrong | None:
        of = seconds[int(now.at)]
        return None if of == "." else Wrong(of, {"now": now.at, "before": before.at})

    episode = Episode(Rule("deck.odd", after, check))
    looks = [look(float(second), State()) for second in range(len(seconds))]
    for before, now in pairwise(looks):
        episode.see(now, before)


def test_a_wait_is_told_when_it_is_due_and_when_it_is_over(recorded: Told) -> None:
    watch(3.0, "...aaa..aaaaa..")
    told = [(each["kind"], each["code"], each["opens"]) for each in recorded]
    assert told == [("health", "deck.odd", False)] * 2
    assert [each["numbers"] for each in recorded] == [
        {"over": False, "now": 11.0, "before": 10.0},
        {"over": True, "lasted_seconds": 5.0},
    ]


def test_the_wait_starts_over_when_something_else_is_wrong(recorded: Told) -> None:
    watch(3.0, ".aabbbbbc")
    assert [each["numbers"] for each in recorded] == [
        {"over": False, "now": 6.0, "before": 5.0},
        {"over": True, "lasted_seconds": 5.0},
    ]


def test_a_rule_with_no_wait_tells_each_one_once_and_no_end(recorded: Told) -> None:
    watch(0.0, ".aab.b")
    assert [each["numbers"] for each in recorded] == [
        {"now": 1.0, "before": 0.0},
        {"now": 3.0, "before": 2.0},
        {"now": 5.0, "before": 4.0},
    ]


def test_a_wait_that_comes_and_goes_is_told_once_in_a_while(recorded: Told) -> None:
    quiet = 60
    watch(2.0, (".aaa.bbb" * 2 + "." + "b" * quiet) * 2)
    told = [each["numbers"].get("now") for each in recorded]
    assert told == [3.0, None, 3.0 + quiet, None, 3.0 + 2 * quiet]
