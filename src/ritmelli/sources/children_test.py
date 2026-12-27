import itertools
import queue
import sys
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from types import SimpleNamespace
from typing import Any

import pytest

from ritmelli.ports.process.child import Child
from ritmelli.sources import children
from ritmelli.sources.children import SourceFailed, SourceLate, SourceQuit

FAKE = """
import json, os, sys, time
seen, held = [], []
for line in sys.stdin:
    request = json.loads(line)
    op = request["op"]
    seen.append(op)
    held.append(request)
    if op == "gone":
        os.close(1)
        time.sleep(9)
    if op == "say":
        print("said", os.getpid(), file=sys.stderr)
    if op == "hang":
        print("hangs", file=sys.stderr)
        time.sleep(9)
    if op == "fetch":
        print(json.dumps({"id": request["id"], "progress": 0.5}), flush=True)
    if op == "late":
        continue
    for each in held:
        answer = {"result": [os.getpid(), each["op"], seen]}
        if each["op"] in ("miss", "bad"):
            answer = {"error": each["op"], "keep": each["op"] == "miss"}
        print(json.dumps({"id": each["id"], **answer}), flush=True)
    held = []
    if op == "quit":
        break
"""
LATE = {"op": "late"}


def fake_argv(_name: str) -> list[str]:
    return [getattr(sys, "_base_executable", sys.executable), "-c", FAKE]


def plant_child(monkeypatch: pytest.MonkeyPatch) -> children.Place:
    empty: children.Place = {}
    one: queue.SimpleQueue[children.Place] = queue.SimpleQueue()
    one.put(empty)
    monkeypatch.setattr(children, "places", one)
    monkeypatch.setattr(children, "argv", fake_argv)
    monkeypatch.setattr(children, "stopped", threading.Event())
    return empty


def asked(op: str) -> Any:
    return children.ask("fake", {"op": op}, 1.0)


@pytest.fixture(autouse=True)
def place(monkeypatch: pytest.MonkeyPatch) -> Iterator[children.Place]:
    yield plant_child(monkeypatch)
    children.close()


@pytest.mark.timeout(5)
def test_the_answer_of_its_id_comes_and_two_timeouts_in_a_row_end_the_child(
    place: children.Place, monkeypatch: pytest.MonkeyPatch
) -> None:
    def past_the_end() -> float:
        answer = '{"id": 7, "result": 0}'
        threading.Timer(0.3, place["fake"].lines.put, [answer]).start()
        return time.monotonic() + 1.0

    steps = iter([time.monotonic, past_the_end])
    monkeypatch.setattr(children, "clock", lambda: next(steps)())
    monkeypatch.setattr(children, "numbers", itertools.count(7))
    with pytest.raises(SourceLate) as late:
        children.ask("fake", LATE, 0.1)
    assert str(late.value) == "the fake source didn't answer in 0.1 s"
    monkeypatch.setattr(children, "clock", time.monotonic)
    first = place["fake"].child
    _, op, seen = asked("echo")
    assert (op, seen) == ("echo", ["late", "echo"])
    with pytest.raises(SourceFailed):
        children.ask("fake", LATE, 0.1)
    assert place["fake"].child is first
    with pytest.raises(SourceFailed):
        children.ask("fake", LATE, 0.1)
    assert first.wait(1.0) is not None
    assert (first.cause, place) == ("late", {})


@pytest.mark.timeout(5)
def test_an_error_keeps_the_child_unless_it_says_not_to_and_a_gone_child_is_killed(
    place: children.Place,
) -> None:
    with pytest.raises(SourceFailed, match=r"^miss$"):
        asked("miss")
    first = place["fake"].child
    with pytest.raises(SourceFailed, match=r"^bad$"):
        asked("bad")
    assert first.wait(1.0) is not None
    asked("echo")
    shut = place["fake"].child
    with pytest.raises(SourceQuit, match=r"^the fake source quit without an answer$"):
        asked("gone")
    assert shut.wait(1.0) is not None
    assert place == {}
    pid = asked("quit")[0]
    assert place["fake"].child.wait(1.0) == 0
    assert asked("echo")[0] != pid


@pytest.mark.timeout(5)
def test_close_ends_each_live_child_and_a_later_request_opens_none(
    place: children.Place,
) -> None:
    asked("echo")
    first = place["fake"].child
    children.close()
    assert first.wait(1.0) is not None
    with pytest.raises(SystemExit):
        asked("echo")


@pytest.mark.timeout(5)
def test_what_a_child_writes_to_stderr_reaches_the_app_after_its_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    told: queue.SimpleQueue[str] = queue.SimpleQueue()
    monkeypatch.setattr(sys, "stderr", SimpleNamespace(write=told.put))
    pid = asked("say")[0]
    assert told.get(timeout=1.0) == f"fake: said {pid}"


def plant_end(monkeypatch: pytest.MonkeyPatch, over: Callable[[], None]) -> None:
    opens = children.open_child

    def spied(
        argv: Sequence[str], heard: Callable[[str | None], None], *rest: Any
    ) -> Child:
        def each(line: str | None) -> None:
            heard(line)
            if line is None:
                over()

        return opens(argv, each, *rest)

    monkeypatch.setattr(children, "open_child", spied)


@pytest.fixture
def ended(monkeypatch: pytest.MonkeyPatch) -> threading.Event:
    end = threading.Event()
    plant_end(monkeypatch, end.set)
    return end


@pytest.mark.timeout(5)
def test_once_gives_each_progress_and_after_the_output_ends_one_answer(
    ended: threading.Event,
) -> None:
    told: list[Any] = []
    children.once("fake", {"op": "fetch"}, None, told.append, told.append)
    assert ended.wait(1.0)
    [progress, (_, op, seen)] = told
    assert (progress, op, seen) == (0.5, "fetch", ["fetch"])


@pytest.mark.timeout(5)
def test_once_whose_timeout_ends_kills_its_child(ended: threading.Event) -> None:
    told: list[Any] = []
    children.once("fake", {"op": "hang"}, 0.3, told.append, told.append)
    assert ended.wait(1.0)
    assert list(map(repr, told)) == [
        "SourceLate('the fake source quit without an answer')"
    ]
