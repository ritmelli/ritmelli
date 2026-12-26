import threading
from collections.abc import Callable
from itertools import count
from typing import Any

import pytest

from ritmelli.diagnostics import box, box_test
from ritmelli.diagnostics.box_test import REGISTRY, Ask
from ritmelli.diagnostics.calls_test import Told
from ritmelli.kernel import Emit, Role, State
from ritmelli.kernel.effect import RAILS, Executor
from ritmelli.kernel.keeper import Keeper
from ritmelli.machine.watch import jobs
from ritmelli.reports.allowlist_test import SECRETS
from ritmelli.sources.run import RESOLVE_TIMEOUT
from ritmelli.sources.standby import PREPARE

type Tell = Callable[..., list[tuple[Any, ...]]]

TOLD_AT = {
    "box": ("stall.box", 5),
    "sound": ("stall.box", 5),
    "storage": ("stall.storage", 30),
    "general": ("stall.general", 30),
    "devices": ("stall.devices", 30),
    "sources": ("stall.sources", 60),
}


def look(watched: jobs.Jobs, now: float, /) -> None:
    for each in watched.threads(now):
        each.see(now)


@pytest.fixture
def told(recorded: Told, monkeypatch: pytest.MonkeyPatch) -> Tell:
    """What a watch that looks once a second tells of a rail. Each thread runs its
    effects in a row, each by its name and for so many seconds. As the watch meets one,
    a thread it does not know yet takes a job too."""
    running = dict[int, box.Job]()

    class Met(jobs.JobThread):
        def __init__(self, job: box.Job, now: float, /) -> None:
            super().__init__(job, now)
            running[-1] = job._replace(thread=-1)

    monkeypatch.setattr(jobs, "running", running)
    monkeypatch.setattr(jobs, "JobThread", Met)

    def tell(rail: str, *threads: list[tuple[str, int]]) -> list[tuple[Any, ...]]:
        numbers = count()
        lived: dict[int, list[box.Job]] = {}
        for thread, effects in enumerate(threads):
            lived[thread] = []
            for name, seconds in effects:
                lived[thread] += [box.Job(next(numbers), rail, name, thread)] * seconds
        recorded.clear()
        watched = jobs.Jobs()
        for second in range(max(map(len, lived.values())) + 2):
            running.clear()
            running.update(
                {n: made[second] for n, made in lived.items() if made[second:]}
            )
            look(watched, float(second))
        return [(each["code"], each.get("job"), each["numbers"]) for each in recorded]

    return tell


def over(seconds: int) -> dict[str, float]:
    return {"over": True, "lasted_seconds": seconds}


def test_a_job_is_told_by_its_name_once_it_passes_the_time_of_its_rail(
    told: Tell, recorded: Told
) -> None:
    for rail in ("box", *RAILS):
        code, due = TOLD_AT[rail]
        assert told(rail, [("OpenDevices", due - 1)]) == []
        assert told(rail, [("OpenDevices", due + 1)]) == [
            (code, "OpenDevices", {"seconds": due}),
            (code, None, over(due + 1)),
        ]
        assert [each["opens"] for each in recorded] == [False, False]


def test_jobs_in_a_row_do_not_add_up_and_the_longest_wait_for_a_track_is_no_stall(
    told: Tell,
) -> None:
    longest = int(PREPARE + RESOLVE_TIMEOUT)
    waits = [("Resolve", longest), ("Resolve", longest)]
    assert told("sources", [*waits, ("SearchTracks", 61)]) == [
        ("stall.sources", "SearchTracks", {"seconds": 60}),
        ("stall.sources", None, over(61)),
    ]


def test_each_thread_of_a_rail_is_told_apart(told: Tell) -> None:
    searches = [("SearchTracks", 3), ("SearchTracks", 80)]
    assert told("sources", [("Resolve", 125)], searches) == [
        ("stall.sources", "Resolve", {"seconds": 60}),
        ("stall.sources", "SearchTracks", {"seconds": 60}),
        ("stall.sources", None, over(80)),
        ("stall.sources", None, over(125)),
    ]


@pytest.mark.parametrize("rail", ["devices", "sound"])
def test_an_effect_that_holds_a_thread_of_the_app_is_told_with_the_line_it_stands_at(
    recorded: Told, rail: str
) -> None:
    entered, left = threading.Event(), threading.Event()

    def held(effect: Ask, emit: Emit, /) -> None:
        entered.set()
        left.wait()
        box_test.runs(effect, emit)

    executors = box.railed({Ask: Executor(Ask, rail, held)})
    keeper = Keeper(box.boxed(REGISTRY), executors, State())
    keeper.start()
    reply = keeper.submit("try", {"fails": " ".join(SECRETS)}, Role.PC, "")
    assert entered.wait(1)
    watched, (code, due) = jobs.Jobs(), TOLD_AT[rail]
    look(watched, 0.0)
    look(watched, float(due))
    left.set()
    assert reply.result(1)
    keeper.stop()
    look(watched, due + 1.0)
    [stall, _] = recorded
    assert (stall["code"], stall["job"]) == (code, "Ask")
    stuck = stall["threads"][0]
    assert stuck["stuck"]
    assert "held" in [each["function"] for each in stuck["frames"]]
    assert not [each for each in SECRETS if each in str(recorded)]
