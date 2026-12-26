from copy import deepcopy
from itertools import count

from ritmelli.ports.session.pace import Pace

CHANGES = ("skip", "previous", "play", "play_queued", "resume")


class Asked:
    """A pace on a clock that only the test moves."""

    def __init__(self, at: float = 0) -> None:
        self.at = at
        self.pace = Pace(lambda: self.at)

    def each(self, *names: str) -> list[bool]:
        return [self.pace.allows(name) for name in names]

    def until_refused(self, name: str) -> int:
        return next(passed for passed in count() if not self.pace.allows(name))


def test_standing_still_a_burst_passes_and_no_more() -> None:
    assert Asked().until_refused("volume") == 40
    assert Asked().until_refused("request") == 6
    asked = Asked()
    assert asked.each(*CHANGES) == [True] * 5
    assert asked.each(*CHANGES) == [False] * 5
    assert asked.each("volume", "pause", "request") == [True] * 3


def test_after_the_burst_so_many_pass_and_an_hour_gives_only_the_burst() -> None:
    asked = Asked()
    kinds = ("request", "skip", "volume")
    assert [asked.until_refused(kind) for kind in kinds] == [6, 5, 29]
    asked.at = 1
    assert asked.until_refused("volume") == 10
    asked.at = 30
    assert asked.until_refused("skip") == 5
    asked.at = 60
    assert asked.until_refused("skip") == 5
    assert asked.until_refused("request") == 4
    asked.at = 3660
    assert [asked.until_refused(kind) for kind in kinds] == [6, 5, 29]


def comes_back_every(seconds: int, name: str) -> None:
    for early in ((), (0.1,), (*range(seconds - 1, 0, -1), 0.1)):
        asked = Asked(1234.567)
        asked.until_refused(name)
        for credit in range(1, 201):
            due = 1234.567 + seconds * credit
            for before in early:
                asked.at = due - before
                assert asked.each("volume", name) == [True, False]
            asked.at = due
            assert asked.until_refused(name) == 1


def test_each_credit_comes_at_its_exact_time_whatever_was_asked_before() -> None:
    comes_back_every(6, "skip")
    comes_back_every(15, "request")


def test_a_refused_command_spends_nothing_and_changes_nothing_kept() -> None:
    asked = Asked()
    asked.until_refused("request")
    assert asked.each(*["request"] * 50) == [False] * 50
    assert asked.until_refused("volume") == 34
    kept = deepcopy(vars(asked.pace))
    asked.at = 0.05
    assert asked.each("skip", "volume", "request") == [False] * 3
    assert vars(asked.pace) == kept
    asked.at = 0.5
    assert asked.until_refused("skip") == 5


def test_a_clock_that_goes_back_refuses_no_one_who_had_credit() -> None:
    asked = Asked(100)
    asked.until_refused("skip")
    asked.at = 165
    assert asked.each("volume") == [True]
    asked.at -= 60
    assert asked.until_refused("skip") == 5
    asked.at += 6
    assert asked.until_refused("skip") == 1
    asked.until_refused("volume")
    asked.at -= 60
    assert asked.each("volume") == [True]
