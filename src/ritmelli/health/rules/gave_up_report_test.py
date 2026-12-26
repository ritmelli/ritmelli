from itertools import cycle

from ritmelli.diagnostics.calls_test import Told
from ritmelli.health.episode_test import look
from ritmelli.health.rule import rules
from ritmelli.health.rules.gave_up import gave_up, queue_stopped
from ritmelli.health.rules.gave_up_test import ALONE, QUEUED, failed
from ritmelli.health.watch import Watch
from ritmelli.sources.standby_told_test import BOT, OFFLINE, REFUSED

BOTH = (gave_up, queue_stopped)


def opened(recorded: Told, *details: str) -> list[bool]:
    """Whether each failure is worth a report, with 3 as the `opens` of both rules. The
    second one, the fourth and so on have a queue."""
    recorded.clear()
    watch = Watch([each._replace(opens=3) for each in rules if each.check in BOTH])
    decks = cycle((ALONE, QUEUED))
    states = [failed(next(decks), each) for each in details]
    for at, state in enumerate((ALONE, *states)):
        watch.see(look(at, state))
    return [each["opens"] for each in recorded]


def test_the_third_failure_is_worth_a_report_with_or_without_a_queue(
    recorded: Told,
) -> None:
    private = REFUSED[5]
    assert opened(recorded, private, BOT, BOT, BOT) == [False, False, True, True]


def test_a_failure_with_no_internet_does_not_count(recorded: Told) -> None:
    ten, three = [OFFLINE[0]] * 10, [OFFLINE[0]] * 3
    failures = [*ten, BOT, BOT, *three, BOT]
    assert opened(recorded, *failures) == [*[False] * 15, True]
