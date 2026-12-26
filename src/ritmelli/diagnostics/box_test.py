import sys
import threading
import time
from collections import Counter
from dataclasses import dataclass
from queue import SimpleQueue
from typing import Any

import pytest

from ritmelli.diagnostics import box
from ritmelli.diagnostics.calls import Record
from ritmelli.kernel import Command, Effect, Emit, Event, Outcome, Role, State, command
from ritmelli.kernel.command import Registry, Rejected
from ritmelli.kernel.command_test import Done
from ritmelli.kernel.effect import Executor
from ritmelli.kernel.keeper import Keeper, Reply


@dataclass(frozen=True)
class Ask(Effect):
    fails: str


@dataclass(frozen=True)
class Asked(Event):
    of: Ask


@command(roles={Role.PC, Role.PHONE, Role.REMOTE}, example={"fails": "nothing"})
@dataclass(frozen=True)
class Try(Command):
    fails: str

    def apply(self, state: State, /) -> Outcome[Done]:
        if self.fails == "apply":
            raise LookupError(self.fails)
        if self.fails == "rule":
            return Outcome(state, rejected=Rejected("kernel.not_allowed"))
        return Outcome(state, reply_on=Ask(self.fails))


@command(roles={Role.PC}, example=None)
@dataclass(frozen=True)
class Shell(Command):
    pass


def reacts(state: State, event: Asked, /) -> Outcome[Done]:
    if event.of.fails == "reaction":
        raise LookupError(event.of.fails)
    return Outcome(state, result=Done(1))


def runs(effect: Ask, emit: Emit, /) -> None:
    if effect.fails == "effect":
        raise LookupError(effect.fails)
    owner = getattr(emit, "__self__", None)
    if isinstance(owner, Keeper):
        owner.post(Asked(effect))


REGISTRY = Registry({"try": Try, "shell": Shell}, (), {("box_test", Asked): reacts})
EXECUTORS: dict[type[Effect], Executor] = {Ask: Executor(Ask, "general", runs)}
FAILS = ("nothing", "apply", "reaction", "effect", "rule")


def replies(
    registry: Registry, executors: dict[type[Effect], Executor], /
) -> list[Reply]:
    keeper = Keeper(registry, executors, State())
    keeper.start()
    asked = [("try", {"fails": each}) for each in FAILS] + [("shell", {})]
    said = [keeper.submit(*each, Role.PC, "").result(1) for each in asked * 30]
    keeper.stop()
    return said


def test_what_keeps_failing_answers_as_before_and_leaves_its_lines_and_its_stack_once(
    recorded: list[Any], capsys: pytest.CaptureFixture[str]
) -> None:
    wrapped = box.boxed(REGISTRY)
    said = replies(wrapped, box.railed(EXECUTORS))
    stacks = capsys.readouterr().err.count("Traceback (most recent call last)")
    faults: list[Record] = [each for each in recorded if not callable(each)]
    told = {
        each["where"]: [frame["function"] for frame in each["fault"]["frames"]]
        for each in faults
    }
    assert told == {"try": ["apply"], "Asked": ["reacts"], "Ask": ["runs"]}
    assert (len(faults), stacks) == (3, 3)
    assert said == replies(REGISTRY, EXECUTORS)
    assert wrapped.reactions["box_test", Asked].__module__ == reacts.__module__


def test_each_step_says_who_asked_or_reacted_how_it_ended_and_its_time_before_its_fault(
    recorded: list[Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    keeper = Keeper(box.boxed(REGISTRY), box.railed(EXECUTORS), State())
    keeper.start()
    roles = (Role.PHONE, Role.PC, Role.REMOTE, Role.PC, Role.PHONE)
    for role, fails in [*zip(roles, FAILS, strict=True), (Role.PUBLIC, "nothing")]:
        keeper.submit("try", {"fails": fails}, role, "").result(1)
    keeper.stop()
    clock = [10.0]

    def lasts(first: Any, *_given: object) -> Any:
        clock.append(clock[-1] + 2.5)
        if first.fails == "effect":
            raise LookupError(first.fails)

    monkeypatch.setattr(time, "perf_counter", lambda: clock[-1])
    timed = box.railed({Ask: Executor(Ask, "general", lasts)})[Ask].run
    timed(Ask("nothing"), print)
    kind = type("Late", (Command,), {"apply": lasts, "ROLES": frozenset[Role]()})
    late = box.boxed(Registry({"late": kind}, (), {("box_test", Asked): lasts}))
    apply = getattr(late.commands["late"], "apply", None)
    works: list[Any] = [apply, late.reactions["box_test", Asked], timed]
    for work in works:
        with pytest.raises(LookupError):
            work(Ask("effect"), Asked(Ask("effect")))
    records: list[Record] = [e if isinstance(e, dict) else e() for e in recorded]
    ends = [("step", 2500.0), *[("step", 2500.0), ("fault", None)] * 3]
    assert [(each["kind"], each.get("ms")) for each in records[-7:]] == ends
    told = [each for each in records[:-7] if each["kind"] == "step"]
    ended = [(e["name"], e.get("role") or e.get("of"), e["result"]) for e in told]
    assert [each for each in ended if each[0] == "try"] == [
        ("try", "phone", "ok"),
        ("try", "pc", "defect"),
        ("try", "remote", "ok"),
        ("try", "pc", "ok"),
        ("try", "phone", "kernel.not_allowed"),
    ]
    assert Counter(each for each in ended if each[0] != "try") == {
        ("Ask", None, "ok"): 2,
        ("Ask", None, "defect"): 1,
        ("Asked", "box_test", "ok"): 1,
        ("Asked", "box_test", "defect"): 1,
    }


def test_with_stderr_on_a_full_disk_each_failure_still_gets_the_same_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def full(_text: str, /) -> int:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(sys.stderr, "write", full)
    said = replies(box.boxed(REGISTRY), box.railed(EXECUTORS))
    assert said == replies(REGISTRY, EXECUTORS)


def test_a_job_that_does_not_end_stays_in_running_with_a_number_of_its_own() -> None:
    began: SimpleQueue[int] = SimpleQueue()
    leave: SimpleQueue[None] = SimpleQueue()

    def holds(*_given: object) -> Any:
        began.put(threading.get_ident())
        leave.get(timeout=1)

    kind = type("Hold", (Command,), {"apply": holds, "ROLES": frozenset[Role]()})
    made = box.boxed(Registry({"hold": kind}, (), {("box_test", Asked): holds}))
    apply = getattr(made.commands["hold"], "apply", None)
    run = box.railed({Ask: Executor(Ask, "devices", holds)})[Ask].run
    seen: list[box.Job] = []
    for work in (apply, made.reactions["box_test", Asked], run, run):
        held = threading.Thread(target=work, args=(None, None))
        held.start()
        thread = began.get(timeout=1)
        seen.append(box.running[thread])
        leave.put(None)
        held.join()
        assert (seen[-1].thread, thread in box.running) == (thread, False)
    jobs = [("box", "hold"), ("box", "Asked"), *[("devices", "Ask")] * 2]
    assert [(each.rail, each.name) for each in seen] == jobs
    assert len({each.number for each in seen}) == len(seen)
