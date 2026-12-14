import warnings
from dataclasses import dataclass
from functools import partial
from queue import SimpleQueue

import pytest

from ritmelli.kernel import Command, Effect, Emit, Event, Outcome, Role, State, command
from ritmelli.kernel.command import Registry
from ritmelli.kernel.command_test import Done
from ritmelli.kernel.effect import Executor
from ritmelli.kernel.keeper import Keeper, Reply, Snapshot, UnawaitedEffect
from ritmelli.kernel.keeper_test import Heard, Resolve, kept, started
from ritmelli.kernel.reaction import Reactions


@dataclass(frozen=True)
class Resolved(Event):
    of: Resolve


@dataclass(frozen=True)
class Ticked(Event, feature="autoplay"):
    pass


@dataclass(frozen=True)
class Bumped(Event, feature="b"):
    pass


@dataclass(frozen=True)
class Fire(Effect):
    tag: str


@command(roles={Role.PC}, example={"ref": "x"})
@dataclass(frozen=True)
class Find(Command):
    ref: str

    def apply(self, state: State, /) -> Outcome[Done]:
        return Outcome(state, reply_on=Resolve(self.ref))


def hear(name: str, state: State, _event: Event, /) -> Outcome[Done]:
    return Outcome(state.put(Heard((*state[Heard].names, name))))


def tick(state: State, _event: Ticked, /) -> Outcome[Done]:
    ticked = state.put(Heard(("ticked",)))
    return Outcome(ticked, effects=(Resolve("x"),), events=(Bumped(),))


def answer(effect: Resolve, emit: Emit, /) -> None:
    emit(Resolved(effect))


def test_each_event_reaches_its_emitter_or_its_feature_in_order_and_a_reply_on_waits(
    request: pytest.FixtureRequest,
) -> None:
    reactions: Reactions = {
        ("route_test", Resolved): partial(hear, "route_test"),
        ("autoplay", Resolved): partial(hear, "autoplay"),
        ("autoplay", Ticked): tick,
        ("b", Bumped): partial(hear, "b"),
    }
    keeper = kept(Registry({"find": Find}, (), reactions), "sound", answer)
    seen: SimpleQueue[Snapshot] = SimpleQueue()
    keeper.subscribe(seen.put)
    reply = keeper.submit("find", {"ref": "x"}, Role.PC, "")
    keeper.post(Ticked())
    started(request, keeper)
    got = [seen.get(timeout=1) for _ in range(4)]
    keeper.stop()
    assert [(now.rev, now.state[Heard].names) for now in got] == [
        (1, ("ticked",)),
        (2, ("ticked", "route_test")),
        (3, ("ticked", "route_test", "autoplay")),
        (4, ("ticked", "route_test", "autoplay", "b")),
    ]
    assert (seen.empty(), reply.result(1)) == (True, Reply(2, None, None))


def stray(state: State, _event: Bumped, /) -> Outcome[Done]:
    return Outcome(state, effects=(Fire("ok"), Resolve("first"), Resolve("second")))


def test_an_effect_whose_answer_only_another_feature_awaits_warns_once_on_stop(
    request: pytest.FixtureRequest,
) -> None:
    ran: SimpleQueue[Effect] = SimpleQueue()

    def record(effect: Effect, _emit: Emit, /) -> None:
        ran.put(effect)

    reactions: Reactions = {
        ("autoplay", Resolved): partial(hear, "autoplay"),
        ("b", Bumped): stray,
    }
    run: dict[type[Effect], Executor] = {
        Resolve: Executor(Resolve, "sound", record),
        Fire: Executor(Fire, "sound", record),
    }
    keeper = started(request, Keeper(Registry({}, (), reactions), run, State()))
    keeper.post(Bumped())
    assert [ran.get(timeout=1) for _ in range(3)] == [
        Fire("ok"),
        Resolve("first"),
        Resolve("second"),
    ]
    with warnings.catch_warnings(record=True) as seen:
        warnings.simplefilter("always")
        keeper.stop()
        keeper.stop()
    assert len(seen) == 1
    assert (seen[0].category, str(seen[0].message), seen[0].filename) == (
        UnawaitedEffect,
        "b sent Resolve with no reaction to its answer",
        __file__,
    )


def test_an_unawaited_effect_fails_a_scenario_under_the_test_warning_filter(
    request: pytest.FixtureRequest,
) -> None:
    ran: SimpleQueue[Effect] = SimpleQueue()

    def record(effect: Effect, _emit: Emit, /) -> None:
        ran.put(effect)

    reactions: Reactions = {
        ("autoplay", Resolved): partial(hear, "autoplay"),
        ("b", Bumped): stray,
    }
    run: dict[type[Effect], Executor] = {
        Resolve: Executor(Resolve, "sound", record),
        Fire: Executor(Fire, "sound", record),
    }
    keeper = started(request, Keeper(Registry({}, (), reactions), run, State()))
    keeper.post(Bumped())
    for _ in range(3):
        ran.get(timeout=1)
    with pytest.raises(
        UnawaitedEffect, match="b sent Resolve with no reaction to its answer"
    ):
        keeper.stop()
