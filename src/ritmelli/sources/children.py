import contextlib
import importlib.util
import itertools
import json
import math
import queue
import sys
import time
from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from threading import Event, Lock, Thread
from typing import Any, LiteralString
from weakref import WeakSet

from ritmelli.kernel import Constant
from ritmelli.kernel.effect import THREADS
from ritmelli.ports.process.child import Child, open_child
from ritmelli.sources.child import argv
from ritmelli.sources.effects import Hit
from ritmelli.sources.offline import offline

REQUESTS = Constant(40, "requests", why="YouTube can refuse a child's old state.")
LIFE = Constant(3600, "s", why="YouTube can refuse a child's old state.")
IDLE = Constant(180, "s", why="YouTube drops a connection idle for 240 s.")
NEAR_END = Constant(60, "s", why="The request after a warm comes seconds later.")
MISSES = Constant(2, "timeouts", why="One late answer keeps a warm child.")
RESERVES = Constant(2, "children", why="The deck and the next ask side by side.")
LATE_MARGIN = Constant(0.1, "s", why="Windows can end a wait two clock ticks early.")

clock = time.monotonic
numbers = itertools.count()


class SourceFailed(Exception): ...


class SourceLate(SourceFailed): ...


class SourceGone(SourceFailed): ...


class NotRequested(SourceFailed): ...


class SourceQuit(ChildProcessError): ...


def how(error: SourceFailed | SourceQuit) -> LiteralString:
    match error:
        case SourceLate():
            return "late"
        case SourceGone() | SourceQuit():
            return "quit"
        case _:
            return "offline" if offline(str(error)) else "refused"


@dataclass
class LiveChild:
    child: Child
    lines: queue.SimpleQueue[str | None]
    born: float
    used: float
    asked: int = 0
    missed: int = 0


Place = dict[str, LiveChild]
places: queue.SimpleQueue[Place] = queue.SimpleQueue()
for _ in range(THREADS["sources"]):
    places.put({})
reserves: defaultdict[str, queue.SimpleQueue[LiveChild]] = defaultdict(
    queue.SimpleQueue
)
reserving = Lock()
living: WeakSet[Child] = WeakSet()
opening = Lock()
stopped = Event()


def split(ref: str) -> tuple[str, str]:
    prefix, _, target = ref.partition(":")
    try:
        found = importlib.util.find_spec(f"ritmelli.sources.{prefix}.source")
    except ModuleNotFoundError:
        found = None
    if found is None:
        raise SourceFailed(f"no source for {prefix}")
    return prefix, target


def hit(data: Mapping[str, Any]) -> Hit:
    return Hit(**data)


def _leave_if_stopped() -> None:
    if stopped.is_set():
        raise SystemExit


def _always() -> bool:
    return True


def _child(
    name: str,
    heard: Callable[[str | None], None],
    timeout: float | None,
    wanted: Callable[[], bool] = _always,
) -> Child:
    def told(line: str) -> None:
        print(f"{name}: {line}", file=sys.stderr)

    def answered(line: str | None) -> None:
        if not stopped.is_set() and wanted():
            heard(line)

    with opening:
        if not wanted():
            raise NotRequested
        _leave_if_stopped()
        child = open_child(argv(name), answered, told, timeout)
        living.add(child)
    return child


def _opened(name: str, now: float) -> LiveChild:
    lines: queue.SimpleQueue[str | None] = queue.SimpleQueue()
    return LiveChild(_child(name, lines.put, None), lines, now, now)


def _kept(place: Place, name: str, now: float, life: float) -> LiveChild | None:
    live = place.get(name)
    if live and (
        live.asked >= REQUESTS
        or now - live.born > life
        or live.child.wait(0) is not None
    ):
        live.child.close()
        live = None
    return live


def _send(live: LiveChild, request: Mapping[str, Any], now: float) -> int:
    number = next(numbers)
    live.used = now
    try:
        live.child.send(json.dumps({"id": number, **request}))
    except OSError as error:
        _leave_if_stopped()
        error.add_note("the child quit")
        raise
    return number


def _answer(name: str, live: LiveChild, number: int, end: float) -> dict[str, Any]:
    while line := live.lines.get(timeout=max(0.0, end - clock())):
        if (answer := json.loads(line))["id"] == number:
            return answer
    raise SourceQuit(f"the {name} source quit without an answer")


def _asked(
    place: Place, name: str, request: Mapping[str, Any], timeout: float, life: float
) -> Any:
    now = clock()
    live = place[name] = _kept(place, name, now, life) or _opened(name, now)
    live.asked += 1
    try:
        answer = _answer(name, live, _send(live, request, now), now + timeout)
    except queue.Empty:
        live.missed += 1
        if live.missed >= MISSES:
            place.pop(name).child.kill("late")
        raise SourceLate(f"the {name} source didn't answer in {timeout:g} s") from None
    except ChildProcessError:
        place.pop(name).child.kill()
        raise
    live.missed = 0
    if answer.get("keep") is False:
        place.pop(name).child.kill()
    if "error" in answer:
        raise SourceFailed(answer["error"])
    return answer["result"]


def ask(name: str, request: Mapping[str, Any], timeout: float) -> Any:
    place = places.get()
    try:
        return _asked(place, name, request, timeout, LIFE)
    finally:
        places.put(place)


def _reserve(name: str) -> None:
    with reserving:
        with contextlib.suppress(queue.Empty):
            for _ in range(reserves[name].qsize()):
                live = reserves[name].get_nowait()
                if _kept({name: live}, name, clock(), math.inf):
                    reserves[name].put(live)
        for _ in range(int(RESERVES) - reserves[name].qsize()):
            now = clock()
            live = _opened(name, now)
            _send(live, {"op": "warm"}, now)
            reserves[name].put(live)


def ask_reserve(name: str, request: Mapping[str, Any], timeout: float) -> Any:
    place: Place = {}
    with contextlib.suppress(queue.Empty):
        while not _kept(place, name, clock(), math.inf):
            place[name] = reserves[name].get_nowait()
    Thread(target=_reserve, args=(name,)).start()
    try:
        return _asked(place, name, request, timeout, math.inf)
    finally:
        for live in place.values():
            live.child.kill("late" if live.missed else "app")


def _expire(child: Child, left: Callable[[], float], expired: list[Child]) -> None:
    while (seconds := left()) > 0:
        if child.wait(seconds) is not None:
            return
    expired.append(child)
    child.kill("late")


def once(
    name: str,
    request: Mapping[str, Any],
    timeout: float | Callable[[], float] | None,
    progress: Callable[[float], None],
    done: Callable[[Any], None],
    wanted: Callable[[], bool] = _always,
) -> None:
    """The child ends after `timeout` seconds. A function gives the seconds until it is
    asked again, and the child ends once it gives none."""
    answering = Lock()
    expired: list[Child] = []
    fixed = None if callable(timeout) else timeout
    late = math.inf if fixed is None else clock() + fixed - LATE_MARGIN
    sent = False

    def finish(outcome: Any) -> None:
        if answering.acquire(blocking=False):
            done(outcome)

    def heard(line: str | None) -> None:
        if line is None:
            killed = any(child.cause == "late" for child in expired)
            gone = SourceLate if killed or clock() >= late else SourceGone
            finish(gone(f"the {name} source quit without an answer"))
            return
        answer: dict[str, Any] = json.loads(line)
        if "progress" in answer:
            progress(answer["progress"])
        else:
            failed = "error" in answer
            finish(SourceFailed(answer["error"]) if failed else answer["result"])

    try:
        child = _child(name, heard, fixed, lambda: sent or wanted())
    except NotRequested:
        return
    if callable(timeout):
        moving = (child, timeout, expired)
        Thread(target=_expire, args=moving, daemon=True).start()
    try:
        line = json.dumps({"id": next(numbers), **request})
        if not wanted():
            return
        sent = True
        child.send(line)
    except OSError as error:
        _leave_if_stopped()
        finish(SourceGone(str(error)))
    finally:
        child.close()


def _free() -> list[Place]:
    free: list[Place] = []
    with contextlib.suppress(queue.Empty):
        while True:
            free.append(places.get_nowait())
    return free


def warm(name: str) -> None:
    now = clock()
    free = _free()
    try:
        for place in free:
            live = _kept(place, name, now, LIFE - NEAR_END)
            if live is None or now - live.used > IDLE:
                live = place[name] = live or _opened(name, now)
                _send(live, {"op": "warm"}, now)
    finally:
        for place in free:
            places.put(place)
    _reserve(name)


def close() -> None:
    """Ends every child as the app closes, one that still answers too. A request it cuts
    is told nothing, and a later one opens no child: SystemExit ends its thread in
    silence."""
    stopped.set()
    with opening:
        for child in living:
            child.kill()
