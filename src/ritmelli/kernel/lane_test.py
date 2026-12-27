import threading
import weakref
from dataclasses import dataclass
from queue import SimpleQueue

import pytest

from ritmelli.kernel import Command, Effect, Emit, Event, Outcome, Role, State, command
from ritmelli.kernel.command import Registry
from ritmelli.kernel.command_test import Done
from ritmelli.kernel.effect import Executor
from ritmelli.kernel.keeper import Keeper, Reply
from ritmelli.kernel.keeper_test import Count, Find, Resolve, Search, kept, started
from ritmelli.kernel.message import message


@dataclass(frozen=True)
class Resolved(Event):
    of: Resolve


@dataclass(frozen=True)
class FeatureResolved(Event, feature="lane_test"):
    of: Resolve


@command(roles={Role.PC}, example={"ref": "x"})
@dataclass(frozen=True)
class Load(Command):
    ref: str

    def apply(self, state: State, /) -> Outcome[Done]:
        return Outcome(state, reply_on=Resolve(self.ref, lane="deck.load"))


def loaded(state: State, _event: Resolved, /) -> Outcome[Done]:
    n = state[Count].n + 1
    return Outcome(state.put(Count(n)), result=Done(n))


def test_a_newer_effect_of_a_lane_supersedes_the_older_reply_and_drops_its_event(
    request: pytest.FixtureRequest,
) -> None:
    sent: SimpleQueue[Resolve] = SimpleQueue()
    registry = Registry(
        {"load": Load},
        (),
        {("lane_test", Resolved): loaded, ("lane_test", FeatureResolved): loaded},
    )
    keeper = started(request, kept(registry, "sound", lambda each, _: sent.put(each)))
    first = keeper.submit("load", {"ref": "x"}, Role.PC, "")
    second = keeper.submit("load", {"ref": "x"}, Role.PC, "")
    older, newer = sent.get(timeout=1), sent.get(timeout=1)
    superseded = message("ritmelli.kernel", "kernel.superseded")
    assert first.result(1) == Reply(0, None, superseded)
    keeper.post(FeatureResolved(older))
    keeper.post(Resolved(newer))
    assert second.result(1) == Reply(1, Done(1), None)


def test_a_superseded_effect_waiting_on_sources_does_not_run(
    request: pytest.FixtureRequest,
) -> None:
    busy: SimpleQueue[threading.Event] = SimpleQueue()
    released = threading.Event()
    ran: list[str] = []

    @command(roles={Role.PC}, example={})
    @dataclass(frozen=True)
    class Skip(Command):
        def apply(self, state: State, /) -> Outcome[Done]:
            effect = Resolve("old", lane="deck.load")
            weakref.finalize(effect, released.set)
            return Outcome(state, reply_on=effect)

    def search(_effect: Search, _emit: Emit, /) -> None:
        resume = threading.Event()
        busy.put(resume)
        resume.wait()

    def resolve(effect: Resolve, emit: Emit, /) -> None:
        ran.append(effect.ref)
        emit(Resolved(effect))

    commands = {"find": Find, "skip": Skip, "load": Load}
    registry = Registry(commands, (Count,), {("lane_test", Resolved): loaded})
    executors: dict[type[Effect], Executor] = {
        Search: Executor(Search, "sources", search),
        Resolve: Executor(Resolve, "sources", resolve),
    }
    keeper = started(request, Keeper(registry, executors, State()))
    for _ in range(2):
        keeper.submit("find", {}, Role.PC, "").result()
    first, second = busy.get(), busy.get()
    request.addfinalizer(first.set)
    request.addfinalizer(second.set)
    old = keeper.submit("skip", {}, Role.PC, "")
    new = keeper.submit("load", {"ref": "new"}, Role.PC, "")
    superseded = message("ritmelli.kernel", "kernel.superseded")
    assert old.result() == Reply(0, None, superseded)
    first.set()
    assert new.result() == Reply(1, Done(1), None)
    assert ran == ["new"]
    assert released.is_set()
