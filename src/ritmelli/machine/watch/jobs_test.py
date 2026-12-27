import threading
from collections.abc import Callable
from itertools import count
from queue import SimpleQueue
from typing import Any

import pytest

from ritmelli.diagnostics import box
from ritmelli.diagnostics.box_test import Ask
from ritmelli.diagnostics.calls import Record
from ritmelli.diagnostics.calls_test import Told
from ritmelli.kernel import Effect
from ritmelli.kernel.effect import RAILS, Executor
from ritmelli.machine.watch import jobs
from ritmelli.machine.watch.start import Clocks, StallWatch
from ritmelli.machine.watch.start_test import NIGHT, SLEPT, Pc, suspended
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
        lived = [list[box.Job]() for _ in threads]
        for thread, effects in enumerate(threads):
            for name, seconds in effects:
                lived[thread] += [box.Job(next(numbers), rail, name, thread)] * seconds
        recorded.clear()
        watched = StallWatch([], Clocks(-2.0, -2.0, 0.0))
        watched.turn(Clocks(-1.0, -1.0, 0.0), last=False)
        for second in range(max(map(len, lived)) + 2):
            for now in (float(second), second + 0.99):
                running.clear()
                current = [made[second] for made in lived if made[second:]]
                running.update({each.thread: each for each in current if each.name})
                watched.turn(Clocks(now, now, 0.0), last=False)
        return [(each["code"], each.get("job"), each["numbers"]) for each in recorded]

    return tell


def over(seconds: int) -> dict[str, float]:
    return {"over": True, "lasted_seconds": seconds}


def both(code: str, job: str, due: int, lasted: int) -> list[tuple[Any, ...]]:
    return [(code, job, {"seconds": due}), (code, None, over(lasted))]


def test_a_job_is_told_by_its_name_once_it_passes_the_time_of_its_rail(
    told: Tell, recorded: Told
) -> None:
    for rail in ("box", *RAILS):
        code, due = TOLD_AT[rail]
        assert told(rail, [("OpenDevices", due - 1)]) == []
        ended = both(code, "OpenDevices", due, due + 1)
        assert told(rail, [("OpenDevices", due + 1)]) == ended
        assert [each["opens"] for each in recorded] == [False, False]


def test_jobs_in_a_row_do_not_add_up_and_the_longest_wait_for_a_track_is_no_stall(
    told: Tell,
) -> None:
    waits = [("Resolve", int(PREPARE + RESOLVE_TIMEOUT))] * 2
    ended = both("stall.sources", "SearchTracks", 60, 61)
    assert told("sources", [*waits, ("SearchTracks", 61)]) == ended
    first = both("stall.devices", "OpenDevices", 30, 31)
    assert told("devices", [("OpenDevices", 31), ("OpenDevices", 31)]) == first
    assert told("devices", [("OpenDevices", 31), ("", 2), ("RunMicSetup", 31)]) == first
    again = both("stall.devices", "OpenDevices", 60, 70)
    assert told("devices", [("OpenDevices", 31), ("OpenDevices", 70)]) == first + again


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
    def held(*turns: Clocks | float, closed: float = 0.0) -> list[Any]:
        monkeypatch.setitem(box.running, 0, box.Job(0, "box", "skip", 0))
        return Pc(recorded, monkeypatch, 0).told(*turns, closed=closed)

    stall = ("stall.box", {"seconds": 5.0})
    ended = ("stall.box", over(6))
    assert held(0.0, 0.0, 0.0, NIGHT, *[0.0] * 6) == [SLEPT, stall, ended]
    assert held(*[0.0] * 6, closed=9.0) == [stall, ("stall.box", over(5))]
    assert held(9.0, *[0.0] * 6) == [suspended(10.0), stall, ended]


def look(watched: jobs.Jobs, /, *turns: float) -> None:
    for now in turns:
        for each in watched.threads(now):
            each.see(now)


def stuck_in(stall: Record, /) -> set[str]:
    """The functions the one thread marked in this line stands in."""
    [stuck] = [each for each in stall["threads"] if "stuck" in each]
    return {each["function"] for each in stuck["frames"]}


def test_two_effects_stuck_on_one_rail_are_each_told_with_its_own_thread_marked(
    recorded: Told,
) -> None:
    entered, left = SimpleQueue[None](), threading.Event()

    def resolves(*_given: object) -> None:
        entered.put(None)
        left.wait()

    def searches(*_given: object) -> None:
        entered.put(None)
        left.wait()

    kinds = type("Resolve", (Effect,), {}), type("Search", (Effect,), {})
    runs = zip(kinds, (resolves, searches), strict=True)
    railed = box.railed({kind: Executor(kind, "sources", run) for kind, run in runs})
    asked = Ask(" ".join(SECRETS))
    threads = [
        threading.Thread(target=each.run, args=(asked, None), daemon=True)
        for each in railed.values()
    ]
    for each in threads:
        each.start()
        entered.get(timeout=1)
    watched = jobs.Jobs()
    look(watched, 0.0, 60.0)
    left.set()
    for each in threads:
        each.join()
    ours = {"resolves", "searches"}
    stands = {e["job"]: stuck_in(e) & ours for e in recorded if not callable(e)}
    assert stands == {"Resolve": {"resolves"}, "Search": {"searches"}}
    assert not [each for each in SECRETS if each in str(recorded)]


def test_a_job_that_ends_while_its_lines_are_taken_is_not_told(
    recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its thread takes another job of the same name, and after that one it waits. The
    third job there does not end, and is told."""
    entered, left = SimpleQueue[None](), SimpleQueue[None]()
    threads = threading.enumerate

    def held(*_given: object) -> None:
        entered.put(None)
        left.get()

    def rail() -> None:
        run = box.railed({Ask: Executor(Ask, "devices", held)})[Ask].run
        run(Ask("first"), print)
        run(Ask("second"), print)
        held()
        run(Ask("third"), print)

    def taken() -> list[threading.Thread]:
        left.put(None)
        entered.get(timeout=1)
        return threads()

    thread = threading.Thread(target=rail, daemon=True)
    thread.start()
    entered.get(timeout=1)
    monkeypatch.setattr(threading, "enumerate", taken)
    watched = jobs.Jobs()
    look(watched, 0.0, 30.0, 31.0, 61.0, 62.0)
    assert all(map(callable, recorded))
    monkeypatch.setattr(threading, "enumerate", threads)
    taken()
    look(watched, 63.0, 93.5)
    left.put(None)
    thread.join(1)
    [stall] = [each for each in recorded if not callable(each)]
    assert stall["numbers"] == {"seconds": 30.5}
