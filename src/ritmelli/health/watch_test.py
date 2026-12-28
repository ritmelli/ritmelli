import threading
import time
from collections.abc import Callable
from pathlib import Path
from queue import SimpleQueue
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from ritmelli.audio.core.meters import Meter
from ritmelli.audio.mock import meter
from ritmelli.diagnostics import uncaught
from ritmelli.diagnostics.calls_test import Told
from ritmelli.diagnostics.uncaught_test import outside_pytest
from ritmelli.features.mix.state import MixState
from ritmelli.health import rule, rules, watch
from ritmelli.health.ends import DeckEnd
from ritmelli.health.ends_test import ended, left
from ritmelli.health.episode_test import look
from ritmelli.health.rule import Check, Look, Rule, Wrong
from ritmelli.kernel import State
from ritmelli.kernel.keeper import Snapshot
from ritmelli.machine.watch.start_test import held_watch

NOW = Snapshot(7, State())
FOLDER = Path("data")
ODD = 'from ritmelli.health.rule import rule\nrule("deck.odd", after=0.0)(min)\n'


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
    monkeypatch.setattr(watch, "shipped", lambda: [Rule("deck.odd", 0.0, check, 0)])


def started(
    read: Callable[[], Meter | None], /
) -> tuple[threading.Thread, Callable[[], None]]:
    before = set(threading.enumerate())
    stop = watch.start(lambda: NOW, read, FOLDER)
    [thread] = set(threading.enumerate()) - before
    return thread, stop


def test_it_looks_at_a_steady_pace_when_there_is_a_meter_and_the_first_look_has_none_before(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pairs: list[tuple[Look, Look]] = []
    only(monkeypatch, lambda now, before: pairs.append((now, before)))
    heard = [None, meter(0, 0.0), None, meter(960, 0.02), meter(1920, 0.04)]
    waits = paced(monkeypatch, len(heard))
    clock = SimpleNamespace(monotonic=iter([1.0, 2.0, 3.0]).__next__)
    monkeypatch.setattr(watch, "time", clock)
    states = [State().put(MixState(volume=each)) for each in (0.1, 0.2, 0.3)]
    shown = iter([Snapshot(7, each) for each in states])
    left()
    ends = [DeckEnd(states[2], 20.0), DeckEnd(states[0], 30.0)]
    for end in ends:
        ended(*end)
    watch.start(shown.__next__, iter(heard).__next__, FOLDER)()
    [(first, itself), (second, before), (_, last)] = pairs
    assert (first is itself, first is before, second is last) == (True, True, True)
    assert first == (1.0, states[0], heard[1], FOLDER, ends[0])
    assert second == (2.0, states[1], heard[3], FOLDER, ends[1])
    assert waits == [watch.LOOK_S] * len(heard)


def test_it_opens_with_a_line_that_counts_each_rule_and_it_loads_no_test_of_the_repo(
    tmp_path: Path, recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "odd.py").write_text(ODD, "utf-8")
    (tmp_path / "odd_test.py").write_text("raise LookupError", "utf-8")
    monkeypatch.setattr(rules, "__path__", [str(tmp_path)])
    found: list[Rule] = []
    for module in (rule, watch):
        monkeypatch.setattr(module, "rules", found)
    paced(monkeypatch, 1)
    watch.start(lambda: NOW, lambda: None, FOLDER)()
    [told] = recorded
    assert (told["kind"], told["code"]) == ("health", "health.watching")
    assert (told["opens"], told["numbers"]) == (False, {"rules": 1})


def test_a_rule_the_installed_app_cannot_load_leaves_one_fault_and_the_app_goes_on(
    tmp_path: Path, recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "broken.py").write_text("raise LookupError", "utf-8")
    monkeypatch.setattr(rules, "__path__", [str(tmp_path)])
    monkeypatch.setattr(watch, "PYTEST_INI", tmp_path / "pytest.ini")
    with outside_pytest(), uncaught.heard():
        watch.start(lambda: NOW, lambda: None, FOLDER)()
    [fault] = recorded
    assert (fault["where"], fault["fault"]["type"]) == ("health", "LookupError")


def test_a_rule_that_raises_leaves_one_fault_and_the_others_go_on(
    recorded: Told,
) -> None:
    ran: list[float] = []

    def broken(now: Look, _before: Look, /) -> Wrong | None:
        ran.append(now.at)
        raise LookupError("Nome Secreto")

    def odd(now: Look, _before: Look, /) -> Wrong:
        return Wrong("busca secreta", {"seconds": now.at})

    both = Rule("deck.broken", 0.0, broken, 0), Rule("deck.odd", 3.0, odd, 0)
    seen = watch.Watch(both)
    for second in range(5):
        seen.see(look(float(second), State()))
    [fault, told] = recorded
    assert (fault["where"], fault["fault"]["type"]) == ("health", "LookupError")
    assert told["code"] == "deck.odd"
    assert told["numbers"] == {"over": False, "seconds": 3.0}
    assert (ran, "ecret" in str(recorded)) == ([0.0], False)


def test_stop_ends_the_thread_in_the_middle_of_its_wait() -> None:
    thread, stop = started(lambda: None)
    began = time.monotonic()
    stop()
    assert time.monotonic() - began < watch.LOOK_S
    assert (thread.daemon, thread.is_alive()) == (True, False)


@pytest.mark.timeout(10)
def test_stop_gives_up_on_a_rule_that_hangs(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    hung, freed = SimpleQueue[None](), threading.Event()

    def slow(_now: Look, _before: Look, /) -> Wrong | None:
        hung.put(None)
        freed.wait()
        return None

    only(monkeypatch, slow)
    stopped = threading.Event()
    monkeypatch.setattr(watch, "Event", lambda: stopped)
    with held_watch(request, monkeypatch, watch, stopped, freed) as workers:
        stop = watch.start(lambda: NOW, lambda: meter(0, 0.0), FOLDER)
        [thread] = workers
        join = Mock(wraps=thread.join)
        monkeypatch.setattr(thread, "join", join)
        hung.get()
        stop()
        asked = join.mock_calls[:]
        assert stopped.is_set()
    assert (asked, watch.STOP_S < 2) == ([call(watch.STOP_S)], True)
