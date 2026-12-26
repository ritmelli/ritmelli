import contextlib
import threading
import time
from collections.abc import Iterator
from typing import Any
from unittest.mock import Mock, call

import pytest

from ritmelli.ports.process.child import Child, open_child
from ritmelli.sources import children
from ritmelli.sources.children_test import asked, plant_child


@pytest.fixture(autouse=True)
def now(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[float]]:
    moment = [0.0]
    monkeypatch.setattr(children, "clock", lambda: moment[0])
    yield moment
    children.close()


@pytest.mark.timeout(10)
def test_a_child_answers_40_requests_and_the_41st_goes_to_a_new_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    place = plant_child(monkeypatch)
    pids = {asked("echo")[0] for _ in range(40)}
    first = place["fake"].child
    assert len(pids) == 1
    assert asked("echo")[0] not in pids
    assert first.wait(1.0) == 0


@pytest.mark.timeout(5)
def test_a_child_3600_s_old_answers_and_one_3601_s_old_is_replaced(
    now: list[float], monkeypatch: pytest.MonkeyPatch
) -> None:
    plant_child(monkeypatch)
    pid = asked("echo")[0]
    now[0] = 3600.0
    assert asked("echo")[0] == pid
    now[0] = 3601.0
    assert asked("echo")[0] != pid


@pytest.mark.timeout(5)
def test_warm_reaches_a_child_idle_for_more_than_180_s(
    now: list[float], monkeypatch: pytest.MonkeyPatch
) -> None:
    plant_child(monkeypatch)
    asked("echo")
    now[0] = 100.0
    asked("echo")
    now[0] = 280.0
    children.warm("fake")
    assert asked("echo")[2] == ["echo", "echo", "echo"]
    now[0] = 461.0
    children.warm("fake")
    assert asked("echo")[2] == ["echo", "echo", "echo", "warm", "echo"]


@pytest.mark.timeout(10)
def test_warm_swaps_a_child_59_s_from_its_end_and_not_one_60_s_from_it(
    now: list[float], monkeypatch: pytest.MonkeyPatch
) -> None:
    plant_child(monkeypatch)
    pid = asked("echo")[0]
    now[0] = 3540.0
    children.warm("fake")
    assert asked("echo") == [pid, "echo", ["echo", "warm", "echo"]]
    now[0] = 3541.0
    children.warm("fake")
    assert asked("echo")[2] == ["warm", "echo"]


@pytest.mark.timeout(5)
def test_close_waits_for_a_child_that_is_being_opened_and_ends_it_too(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plant_child(monkeypatch)
    coming, opened = threading.Event(), list[Child]()

    def slow(*given: Any) -> Child:
        coming.set()
        time.sleep(0.2)
        opened.append(open_child(*given))
        return opened[-1]

    def warm() -> None:
        with contextlib.suppress(SystemExit):
            children.warm("fake")

    monkeypatch.setattr(children, "open_child", slow)
    warming = threading.Thread(target=warm)
    warming.start()
    assert coming.wait(1.0)
    children.close()
    warming.join()
    assert [each.wait(1.0) is None for each in opened] == [False]


@pytest.mark.timeout(10)
def test_a_limit_that_moves_ends_the_child_only_once_no_time_is_left(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plant_child(monkeypatch)
    opened: list[tuple[float | None, Child, Mock]] = []

    def opening(*asked: Any) -> Child:
        child = open_child(*asked)
        wait = Mock(wraps=child.wait)
        monkeypatch.setattr(child, "wait", wait)
        opened.append((asked[-1], child, wait))
        return child

    monkeypatch.setattr(children, "open_child", opening)
    told: list[object] = []
    hung, ended = [0.1, 0.2, 0.0, 60.0], [60.0, 0.0]
    for op, left in (("hang", hung), ("late", ended)):
        before = set(threading.enumerate())
        children.once(
            "fake", {"op": op}, lambda left=left: left.pop(0), told.append, told.append
        )
        started = set(threading.enumerate()) - before
        assert all(thread.daemon for thread in started)
        for thread in started:
            thread.join(5.0)
    assert list(map(type, told)) == [children.SourceLate, children.SourceGone]
    assert (hung, ended) == ([60.0], [0.0])
    ends = [(limit, child.cause, wait.mock_calls) for limit, child, wait in opened]
    assert ends == [(None, "late", [call(0.1), call(0.2)]), (None, None, [call(60.0)])]


def test_a_child_is_late_only_when_its_limit_ended_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("ritmelli.ports.process.child.terminate", Mock())
    told: list[children.SourceFailed] = []
    for code in (None, 70):
        process, left = Mock(), [60.0, 0.0]
        process.poll.return_value = code
        opened = Mock(return_value=Child(process))
        monkeypatch.setattr(children, "open_child", opened)
        before = set(threading.enumerate())
        children.once("planted", {}, left.pop, lambda _: None, told.append)
        for thread in set(threading.enumerate()) - before:
            thread.join(5.0)
        opened.call_args.args[1](None)
        assert left == [60.0]
    assert list(map(children.how, told)) == ["late", "quit"]
