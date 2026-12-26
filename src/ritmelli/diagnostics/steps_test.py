import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, get_type_hints
from unittest.mock import Mock, call

import pytest

from ritmelli.diagnostics import calls
from ritmelli.diagnostics.journal import FILE, journal
from ritmelli.diagnostics.journal_test import lines
from ritmelli.diagnostics.steps import Recent
from ritmelli.diagnostics.trace_test import SECRETS
from ritmelli.kernel import Effect, Event, Outcome, Rejected, Role, State
from ritmelli.kernel.command import Command, Result

STATE = State()


@dataclass(frozen=True)
class Settled(Event, feature="queue"):
    moved: bool = True
    title: str = ""


@dataclass(frozen=True)
class Play(Command):
    request: str
    now: bool = True
    where: Literal["shelf", "link"] = "link"


@dataclass(frozen=True)
class Pick(Effect):
    title: str
    seconds: float = 187.5
    on: bool = False
    again: bool | None = True
    unset: bool | None = None
    where: Literal["shelf", "link"] = "shelf"
    how: Literal["now", "next"] | None = "next"
    either: bool | str = True
    times: int = 2
    left: float | None = 42.5
    plays: int | None = 3
    listed: tuple[bool, ...] = (True,)
    inner: Settled = Settled()

    @property
    def whole(self) -> bool:
        return self.seconds > 1

    @property
    def label(self) -> str:
        return self.title


@dataclass(frozen=True)
class Wait(Effect):
    pass


@dataclass(frozen=True)
class Torn(Effect):
    error: type[Exception] = LookupError

    @property
    def whole(self) -> bool:
        raise self.error


PICK = Pick("One")
WAITS = Outcome[Any](STATE, effects=(Wait(),))


def test_a_step_has_no_text_and_no_number_of_what_it_ran(
    recorded: list[Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(time, "time", lambda: 1767225600.25)
    monkeypatch.setattr(time, "monotonic", lambda: calls.BEGAN + 1.23456)
    monkeypatch.setattr(time, "perf_counter", lambda: 11.2345678)
    recent = Recent()
    when = {"at": "2026-01-01T00:00:00.250Z", "up": 1.235}
    step = when | {"kind": "step", "opens": False, "result": "ok", "ms": 234.6}
    held = {"on": False, "again": True, "where": "shelf", "how": "next", "whole": True}
    moved = {"name": "Settled", "of": "queue", "fields": {"moved": True}}
    picked = {"name": "Pick", "fields": held}
    played = {"name": "play", "role": "pc", "fields": {"now": True, "where": "link"}}
    told = list[calls.Record]()
    for secret in SECRETS:
        pick = Pick(secret, either=secret, lane=secret)
        refused = Outcome[Any](STATE, rejected=Rejected("no.room", title=secret))
        recent.add("Pick", None, None, (pick, print), 10.0, None)
        recent.add("Settled", "queue", None, (STATE, Settled()), 11.0, refused)
        recent.add("wait", None, Role.PHONE, (Wait(), STATE), 11.0, OSError(secret))
        told += [
            step | {"name": "Pick", "ms": 1234.6, "fields": held},
            step | moved | {"result": "no.room"},
            step | {"name": "wait", "role": "phone", "result": "defect"},
        ]
        ends = {"ok": WAITS, "no.room": refused, "defect": OSError(secret)}
        for result, done in ends.items():
            recent.add("play", None, Role.PC, (Play(secret), STATE), 11.0, done)
            recent.add("Pick", None, None, (pick, print), 11.0, done)
            given = STATE, Settled(title=secret)
            recent.add("Settled", "queue", None, given, 11.0, done)
            told += [step | ran | {"result": result} for ran in (played, picked, moved)]
    assert calls.stamped({}) == when
    monkeypatch.setattr(time, "time", lambda: 1767229200.75)
    monkeypatch.setattr(time, "monotonic", lambda: calls.BEGAN + 3601.5)
    assert recent(99) == told
    assert [made() for made in recorded] == told
    with journal(tmp_path, {}):
        for made in recorded:
            calls.tell_later(made)
    assert lines(tmp_path / FILE)[1:-1] == told


def test_what_repeats_and_ends_well_is_only_a_count_in_the_next_step(
    recorded: list[Any],
) -> None:
    recent, waits = Recent(), WAITS.effects
    for name, done in (
        ("Waited", WAITS),
        ("Waited", WAITS),
        ("Waited", Outcome[Any](STATE)),
        ("Waited", Outcome[Any](State(), effects=waits)),
        ("Waited", Outcome[Any](STATE, effects=(*waits, PICK))),
        ("Waited", Outcome[Any](STATE, effects=waits, events=(Settled(),))),
        ("Waited", Outcome[Any](STATE, effects=waits, rejected=Rejected("no.room"))),
        ("Waited", LookupError()),
        ("Settled", WAITS),
        ("Wait", WAITS),
        ("waveform", WAITS),
        ("DrawWaveform", WAITS),
        ("WaveformDrawn", WAITS),
        ("DownloadProgressed", WAITS),
        ("DownloadProgressed", LookupError()),
        ("Settled", WAITS),
        ("Wait", None),
        ("waveform", Outcome[Any](STATE, reply_on=PICK)),
        ("DrawWaveform", None),
        ("WaveformDrawn", Outcome[Any](STATE, result=Result())),
        ("DownloadProgressed", Outcome[Any](State())),
        ("waveform", Outcome[Any](STATE, rejected=Rejected("no.room"))),
        ("Pick", None),
    ):
        recent.add(name, "queue", None, (STATE, Settled(title="One")), 0.0, done)
    for name, role in (("Wait", None), ("DrawWaveform", None), ("waveform", Role.PC)):
        recent.add(name, None, role, (PICK, STATE), 0.0, role and WAITS)
    recent.add("waveform", None, Role.PC, (PICK, STATE), 0.0, LookupError())
    told = [(each["name"], each["result"], each.get("counted")) for each in recent(99)]
    assert told == [
        ("Waited", "ok", 2),
        *[("Waited", "ok", None)] * 3,
        ("Waited", "no.room", None),
        ("Waited", "defect", None),
        ("Settled", "ok", None),
        ("DownloadProgressed", "defect", 5),
        ("Settled", "ok", None),
        ("waveform", "no.room", 5),
        ("Pick", "ok", None),
        ("waveform", "defect", 3),
    ]
    assert "One" not in str(recent(99))
    assert [made() for made in recorded] == recent(99)
    recent.add("waveform", None, Role.PHONE, (PICK, STATE), 0.0, WAITS)
    recent.refuse("waveform", Role.PHONE, "no.room", 1.2345678)
    [step] = recent(1)
    assert [made() for made in recorded] == recent(99)
    del step["at"], step["up"]
    ended = {"role": "phone", "result": "no.room", "ms": 1234.6, "counted": 1}
    assert step == {"kind": "step", "opens": False, "name": "waveform", **ended}


def test_the_fields_of_a_class_are_looked_at_only_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    @dataclass(frozen=True)
    class Fresh(Effect):
        on: bool = True

    looks = Mock(wraps=get_type_hints)
    monkeypatch.setattr("ritmelli.diagnostics.steps.get_type_hints", looks)
    recent = Recent()
    for ran in (Fresh(), PICK, Fresh()):
        recent.add("Fresh", None, None, (ran, print), 0.0, None)
    first, _, again = recent(9)
    assert first["fields"] == again["fields"] == {"on": True}
    assert looks.call_args_list.count(call(Fresh)) == 1


def test_the_last_steps_come_oldest_first_also_while_another_is_added() -> None:
    recent = Recent()

    def adds(n: int, /) -> None:
        recent.add(str(n), None, None, (PICK, print), 0.0, None)

    class Two:
        def __index__(self) -> int:
            """As another thread adds one while this one reads."""
            adds(1003)
            return 2

    for n in range(1003):
        adds(n)
    meanwhile: Any = Two()
    names = [[each["name"] for each in recent(n)] for n in (5000, 0, meanwhile, 1)]
    assert names == [[*map(str, range(3, 1003))], [], ["1001", "1002"], ["1003"]]


@pytest.mark.usefixtures("recorded")
def test_steps_that_cross_are_told_in_the_order_they_are_kept() -> None:
    recent = Recent()
    told, rivals = list[str](), list[threading.Thread]()

    def put(made: Callable[[], calls.Record], /) -> None:
        name = made()["name"]
        if name == "first":
            refused = ("another thread", Role.PC, "no.room", 0.0)
            rivals.append(threading.Thread(target=recent.refuse, args=refused))
            rivals[0].start()
            rivals[0].join(0.2)
        told.append(name)

    calls.record_with(put)
    recent.add("first", None, None, (PICK, print), 0.0, None)
    rivals[0].join()
    names = ["first", "another thread"]
    assert told == [each["name"] for each in recent(9)] == names


def test_a_step_that_cannot_be_made_is_a_fault_and_the_next_one_comes_out(
    recorded: list[Any],
) -> None:
    recent = Recent()
    recent.add("Torn", None, None, (Torn(), print), 0.0, None)
    recent.add("Torn", None, None, (Torn(TypeError), print), 0.0, None)
    recent.add("Settled", "queue", None, (STATE, Settled()), 0.0, Outcome(STATE))
    [fault, other, step] = recorded
    assert (fault["where"], fault["fault"]["type"]) == ("Torn", "LookupError")
    assert (other["opens"], other["fault"]["type"]) == (True, "TypeError")
    assert [step()] == recent(9)
    assert step()["name"] == "Settled"
