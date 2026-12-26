import threading
from queue import SimpleQueue

import pytest

from ritmelli.diagnostics import box, box_test
from ritmelli.diagnostics.box_test import REGISTRY, Ask
from ritmelli.diagnostics.calls import Record
from ritmelli.diagnostics.calls_test import Told
from ritmelli.kernel import Effect, Emit, Role, State
from ritmelli.kernel.effect import Executor
from ritmelli.kernel.keeper import Keeper
from ritmelli.machine.watch import jobs
from ritmelli.machine.watch.jobs_test import TOLD_AT
from ritmelli.reports.allowlist_test import SECRETS


def look(watched: jobs.Jobs, now: float, /) -> None:
    for each in watched.threads(now):
        each.see(now)


def stuck_in(stall: Record, /) -> set[str]:
    """The functions the one thread marked in this line stands in."""
    [stuck] = [each for each in stall["threads"] if "stuck" in each]
    return {each["function"] for each in stuck["frames"]}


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
    [stall, _] = [each for each in recorded if not callable(each)]
    assert (stall["code"], stall["job"]) == (code, "Ask")
    stuck = stall["threads"][0]
    assert stuck["stuck"]
    assert "held" in [each["function"] for each in stuck["frames"]]
    assert not [each for each in SECRETS if each in str(recorded)]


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
    threads = [
        threading.Thread(target=each.run, args=(kind(), None), daemon=True)
        for kind, each in railed.items()
    ]
    for each in threads:
        each.start()
        entered.get(timeout=1)
    watched = jobs.Jobs()
    look(watched, 0.0)
    look(watched, 60.0)
    left.set()
    for each in threads:
        each.join()
    ours = {"resolves", "searches"}
    stands = {e["job"]: stuck_in(e) & ours for e in recorded if not callable(e)}
    assert stands == {"Resolve": {"resolves"}, "Search": {"searches"}}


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
    for now in (0.0, 30.0, 31.0, 61.0, 62.0):
        look(watched, now)
    assert all(map(callable, recorded))
    monkeypatch.setattr(threading, "enumerate", threads)
    taken()
    look(watched, 63.0)
    look(watched, 93.5)
    left.put(None)
    thread.join(1)
    [told] = [each for each in recorded if not callable(each)]
    assert (told["numbers"], thread.is_alive()) == ({"seconds": 30.5}, False)
