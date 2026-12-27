import contextlib
import queue
import sys
import threading
from collections.abc import Callable, Iterator
from types import SimpleNamespace
from typing import Any

import pytest

from ritmelli.ports.process.child import Child, open_child
from ritmelli.sources import children
from ritmelli.sources.children_test import LATE, plant_child, plant_end

Kept = queue.SimpleQueue[children.LiveChild]
ECHO = {"op": "echo"}
HANG = {"op": "hang"}
OPENS_S = 3.0


@pytest.fixture(autouse=True)
def kept(monkeypatch: pytest.MonkeyPatch) -> Iterator[Kept]:
    plant_child(monkeypatch)
    reserves = Kept()
    monkeypatch.setattr(children, "reserves", {"fake": reserves})
    yield reserves
    children.close()


@pytest.fixture(autouse=True)
def held(monkeypatch: pytest.MonkeyPatch) -> list[threading.Thread]:
    started = list[threading.Thread]()

    def later(target: Callable[..., None], args: tuple[Any, ...]) -> SimpleNamespace:
        each = threading.Thread(target=target, args=args)
        return SimpleNamespace(start=lambda: started.append(each))

    monkeypatch.setattr(children, "Thread", later)
    return started


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> list[Child]:
    each = list[Child]()

    def spied(*args: Any) -> Child:
        each.append(open_child(*args))
        return each[-1]

    monkeypatch.setattr(children, "open_child", spied)
    return each


def replaced(held: list[threading.Thread]) -> None:
    for each in held:
        each.start()
    for each in held:
        each.join()
    held.clear()


@pytest.mark.timeout(5)
def test_a_lookup_takes_a_warmed_reserve_that_ends_after_its_answer_or_limit_and_is_replaced(
    kept: Kept,
    held: list[threading.Thread],
    opened: list[Child],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = [0.0]
    monkeypatch.setattr(children, "clock", lambda: now[0])
    children.warm("fake")
    warmed = kept.qsize()
    now[0] = 3601.0
    children.warm("fake")
    pid, _, seen = children.ask_reserve("fake", ECHO, OPENS_S)
    replaced(held)
    rest = [kept.get_nowait() for _ in range(2)]
    *_, alone = children.ask_reserve("fake", ECHO, OPENS_S)
    for live in rest:
        kept.put(live)
    children.close()
    assert (warmed, pid, seen, alone) == (2, opened[1].pid, ["warm", "echo"], ["echo"])
    assert opened[1].wait(1.0) is not None
    assert None not in [live.child.wait(1.0) for live in rest]
    children.stopped.clear()
    with pytest.raises(children.SourceLate):
        children.ask_reserve("fake", LATE, 0.1)
    assert (opened[1].cause, opened[-1].cause) == ("app", "late")


@pytest.mark.timeout(5)
def test_the_reserves_stay_at_their_count_after_a_warm_before_a_replacement_or_two_at_once(
    kept: Kept, held: list[threading.Thread], monkeypatch: pytest.MonkeyPatch
) -> None:
    children.warm("fake")
    children.ask_reserve("fake", ECHO, OPENS_S)
    children.warm("fake")
    counts = [kept.qsize()]
    replaced(held)
    counts.append(kept.qsize())
    children.ask_reserve("fake", ECHO, OPENS_S)
    children.ask_reserve("fake", ECHO, OPENS_S)
    meet = threading.Barrier(2, timeout=0.5)

    def met(*args: Any) -> Child:
        with contextlib.suppress(threading.BrokenBarrierError):
            meet.wait()
        return open_child(*args)

    monkeypatch.setattr(children, "open_child", met)
    replaced(held)
    counts.append(kept.qsize())
    assert counts == [children.RESERVES] * 3


@pytest.mark.timeout(5)
def test_a_lookup_passes_over_a_reserve_that_died_and_takes_the_next(
    kept: Kept, held: list[threading.Thread], opened: list[Child]
) -> None:
    children.warm("fake")
    opened[1].kill()
    opened[1].wait(1.0)
    pid, _, seen = children.ask_reserve("fake", ECHO, OPENS_S)
    replaced(held)
    opened[4].kill()
    opened[4].wait(1.0)
    children.ask_reserve("fake", ECHO, OPENS_S)
    replaced(held)
    pool = [kept.get_nowait() for _ in range(kept.qsize())]
    for live in pool:
        kept.put(live)
    running = sum(live.child.wait(0) is None for live in pool)
    told = (opened[2].pid, ["warm", "echo"], children.RESERVES)
    assert (pid, seen, running) == told


@pytest.mark.timeout(5)
def test_a_lookup_during_a_refill_takes_the_live_reserve_and_the_count_still_fills(
    kept: Kept,
    opened: list[Child],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    children.warm("fake")
    dead = opened[1]
    dead.kill()
    dead.wait(1.0)
    looked = list[Any]()

    def read(timeout: float) -> int | None:
        looked.append(children.ask_reserve("fake", ECHO, OPENS_S))
        return Child.wait(dead, timeout)

    monkeypatch.setattr(dead, "wait", read)
    children.warm("fake")
    [(pid, _, seen)] = looked
    told = (opened[2].pid, ["warm", "echo"], children.RESERVES)
    assert (pid, seen, kept.qsize()) == told


@pytest.mark.timeout(5)
def test_close_ends_every_child_tells_no_request_it_cuts_and_lets_a_later_one_open_none(
    opened: list[Child], monkeypatch: pytest.MonkeyPatch
) -> None:
    over = threading.Semaphore(0)
    plant_end(monkeypatch, over.release)
    children.warm("fake")
    hangs = threading.Semaphore(0)
    told = list[Any]()

    def write(text: str) -> None:
        if "hangs" in text:
            hangs.release()

    def ask() -> None:
        with contextlib.suppress(children.SourceLate):
            told.append(children.ask("fake", HANG, 1.5))

    monkeypatch.setattr(sys, "stderr", SimpleNamespace(write=write))
    children.once("fake", HANG, None, told.append, told.append)
    children.ask("fake", ECHO, OPENS_S)
    assert hangs.acquire(timeout=OPENS_S)
    asking = threading.Thread(target=ask, daemon=True)
    asking.start()
    assert hangs.acquire(timeout=1.0)
    kill, ends_heard = Child.kill, list[bool]()

    def killed(child: Child, cause: Any = "app") -> None:
        alive = child in opened and child.wait(0) is None
        kill(child, cause)
        if alive:
            child.wait(1.0)
            ends_heard.append(over.acquire(timeout=1.0))

    monkeypatch.setattr(Child, "kill", killed)
    children.close()
    assert ends_heard == [True] * len(opened)
    with pytest.raises(SystemExit):
        children.ask_reserve("fake", ECHO, 1.0)
    asking.join()
    assert (len(opened), told) == (4, [])


@pytest.mark.timeout(5)
def test_a_request_whose_child_close_ends_before_it_is_sent_is_told_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def cut(*given: Any) -> Child:
        child = open_child(*given)
        children.stopped.set()
        child.kill()
        child.wait(1.0)
        return child

    monkeypatch.setattr(children, "open_child", cut)
    over = threading.Semaphore(0)
    plant_end(monkeypatch, over.release)
    told = list[Any]()
    with pytest.raises(SystemExit):
        children.ask("fake", ECHO, 1.0)
    children.stopped.clear()
    with pytest.raises(SystemExit):
        children.once("fake", ECHO, None, told.append, told.append)
    assert all(over.acquire(timeout=3.0) for _ in ("ask", "once"))
    assert told == []
