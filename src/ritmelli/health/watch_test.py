import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from ritmelli.audio.core.meters import Meter
from ritmelli.audio.mock import meter
from ritmelli.diagnostics.calls_test import Told
from ritmelli.health import rule, rules, watch
from ritmelli.health.episode_test import look
from ritmelli.health.rule import Check, Look, Rule, Wrong
from ritmelli.kernel import State
from ritmelli.kernel.keeper import Snapshot

NOW = Snapshot(7, State())
FOLDER = Path("data")


def paced(monkeypatch: pytest.MonkeyPatch, laps: int, /) -> list[float | None]:
    """The watch makes `laps` laps with no real wait. Gives each wait it asked for."""
    asked: list[float | None] = []

    def wait(_event: threading.Event, seconds: float | None = None) -> bool:
        asked.append(seconds)
        return len(asked) >= laps

    no_wait = type("NoWait", (threading.Event,), {"wait": wait})
    monkeypatch.setattr(watch, "Event", no_wait)
    return asked


def only(monkeypatch: pytest.MonkeyPatch, check: Check, /) -> None:
    monkeypatch.setattr(watch, "shipped", lambda: [Rule("deck.odd", 0.0, check)])


def started(
    read: Callable[[], Meter | None], /
) -> tuple[threading.Thread, Callable[[], None]]:
    before = set(threading.enumerate())
    stop = watch.start(lambda: NOW, read, FOLDER)
    [thread] = set(threading.enumerate()) - before
    return thread, stop


def test_it_looks_once_a_second_when_there_is_a_meter_and_the_first_look_has_none_before(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pairs: list[tuple[Look, Look]] = []
    only(monkeypatch, lambda now, before: pairs.append((now, before)))
    heard = [None, meter(0, 0.0), None, meter(960, 0.02)]
    waits, began = paced(monkeypatch, len(heard)), time.monotonic()
    watch.start(lambda: NOW, iter(heard).__next__, FOLDER)()
    [(first, itself), (second, before)] = pairs
    assert (first is itself, first is before) == (True, True)
    assert first[1:] == (NOW.state, heard[1], FOLDER)
    assert second[1:] == (NOW.state, heard[3], FOLDER)
    assert began <= first.at <= second.at <= time.monotonic()
    assert waits == [1.0] * len(heard)


@pytest.mark.parametrize("installed", [False, True])
def test_it_opens_with_a_line_that_counts_each_rule_and_it_loads_no_test_of_the_repo(
    installed: bool, tmp_path: Path, recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    if installed:
        monkeypatch.setattr(watch, "PYTEST_INI", tmp_path / "pytest.ini")
    found: list[Rule] = []
    inside = f"{rules.__name__}."
    for module in (rule, watch):
        monkeypatch.setattr(module, "rules", found)
    for name in [each for each in sys.modules if each.startswith(inside)]:
        monkeypatch.delitem(sys.modules, name)
    paced(monkeypatch, 1)
    watch.start(lambda: NOW, lambda: None, FOLDER)()
    files = Path(rules.__path__[0]).glob("*.py")
    counts = {each.stem: each.read_text("utf-8").count("\n@rule(") for each in files}
    written = sum(counts.values())
    [told] = recorded
    assert (told["kind"], told["code"]) == ("health", "health.watching")
    assert (told["opens"], told["numbers"]) == (False, {"rules": written})
    assert len(found) == written > 0
    loaded = {each.removeprefix(inside) for each in sys.modules if inside in each}
    assert installed or loaded == {name for name, count in counts.items() if count}


def test_a_rule_that_raises_leaves_one_fault_and_the_others_go_on(
    recorded: Told,
) -> None:
    ran: list[float] = []

    def broken(now: Look, _before: Look, /) -> Wrong | None:
        ran.append(now.at)
        raise LookupError("Nome Secreto")

    def odd(now: Look, _before: Look, /) -> Wrong:
        return Wrong("busca secreta", {"seconds": now.at})

    seen = watch.Watch([Rule("deck.broken", 0.0, broken), Rule("deck.odd", 3.0, odd)])
    for second in range(5):
        seen.see(look(float(second), State()))
    [fault, told] = recorded
    assert (fault["where"], fault["fault"]["type"]) == ("watch", "LookupError")
    assert told["code"] == "deck.odd"
    assert told["numbers"] == {"over": False, "seconds": 3.0}
    assert (ran, "ecret" in str(recorded)) == ([0.0], False)


def test_stop_ends_the_thread_in_the_middle_of_its_wait() -> None:
    thread, stop = started(lambda: None)
    began = time.monotonic()
    stop()
    assert time.monotonic() - began < 1
    assert (thread.daemon, thread.is_alive()) == (True, False)


@pytest.mark.timeout(10)
def test_stop_waits_a_second_at_most_for_a_rule_that_hangs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hung, freed = threading.Event(), threading.Event()

    def slow(_now: Look, _before: Look, /) -> Wrong | None:
        hung.set()
        freed.wait(5)
        return None

    only(monkeypatch, slow)
    thread, stop = started(lambda: meter(0, 0.0))
    assert hung.wait(5)
    began = time.monotonic()
    stop()
    took = time.monotonic() - began
    freed.set()
    thread.join(5)
    assert (0.9 < took < 2, thread.is_alive()) == (True, False)
