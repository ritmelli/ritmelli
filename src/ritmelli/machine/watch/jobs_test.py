from collections.abc import Callable
from itertools import count
from typing import Any

import pytest

from ritmelli.diagnostics import box
from ritmelli.diagnostics.calls_test import Told
from ritmelli.kernel.effect import RAILS
from ritmelli.machine.watch import jobs
from ritmelli.machine.watch.start import Clocks, StallWatch
from ritmelli.machine.watch.start_test import NIGHT, SLEPT, Pc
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


@pytest.fixture
def told(recorded: Told, monkeypatch: pytest.MonkeyPatch) -> Tell:
    """What the watch tells of a rail, with a turn at each second and one just before
    the next. In its first turn nothing runs. Each thread runs its effects in a row,
    each by its name and for so many seconds. As the watch meets one, a thread it does
    not know yet takes a job too. An effect with no name is a wait of its thread."""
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
        watched = StallWatch([], Clocks(-2.0, -2.0, 0.0))
        watched.turn(Clocks(-1.0, -1.0, 0.0), last=False)
        for second in range(max(map(len, lived.values())) + 2):
            for now in (float(second), second + 0.99):
                running.clear()
                current = [made[second] for made in lived.values() if made[second:]]
                running.update({each.thread: each for each in current if each.name})
                watched.turn(Clocks(now, now, 0.0), last=False)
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
    first = [
        ("stall.devices", "OpenDevices", {"seconds": 30}),
        ("stall.devices", None, over(31)),
    ]
    assert told("devices", [("OpenDevices", 31), ("OpenDevices", 31)]) == first
    assert told("devices", [("OpenDevices", 31), ("", 2), ("RunMicSetup", 31)]) == first
    assert told("devices", [("OpenDevices", 31), ("OpenDevices", 70)]) == [
        *first,
        ("stall.devices", "OpenDevices", {"seconds": 60}),
        ("stall.devices", None, over(70)),
    ]


def test_each_thread_of_a_rail_is_told_apart(told: Tell) -> None:
    searches = [("SearchTracks", 3), ("SearchTracks", 80)]
    assert told("sources", [("Resolve", 125)], searches) == [
        ("stall.sources", "Resolve", {"seconds": 60}),
        ("stall.sources", "SearchTracks", {"seconds": 60}),
        ("stall.sources", None, over(80)),
        ("stall.sources", None, over(125)),
    ]
    every = told("general", *[[("StartVoiceChanger", 31)]] * 6)
    assert [each[1] for each in every] == [*["StartVoiceChanger"] * 6, *[None] * 6]


def test_a_job_that_holds_the_app_open_is_told_twice_and_without_the_night_asleep(
    recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    def held(
        *turns: Clocks | float, closed: Clocks | float = 0.0
    ) -> list[tuple[str, Any]]:
        monkeypatch.setitem(box.running, 0, box.Job(0, "box", "skip", 0))
        return Pc(recorded, monkeypatch, 0).told(*turns, closed=closed)

    stall = ("stall.box", {"seconds": 5.0})
    ended = ("stall.box", over(6))
    assert held(0.0, 0.0, 0.0, NIGHT, *[0.0] * 6) == [SLEPT, stall, ended]
    assert held(*[0.0] * 6, closed=NIGHT) == [stall, ("stall.box", over(5))]
    assert held(NIGHT, *[0.0] * 6) == [SLEPT, stall, ended]
