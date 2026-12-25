import sys
from dataclasses import dataclass
from queue import SimpleQueue

import pytest

from ritmelli.kernel import (
    Command,
    Effect,
    Event,
    Outcome,
    Rejected,
    Role,
    State,
    command,
    message,
)
from ritmelli.kernel.command import Registry
from ritmelli.kernel.command_test import Done
from ritmelli.kernel.keeper import Reply, Snapshot
from ritmelli.kernel.keeper_test import Count, Resolve, kept, started
from ritmelli.kernel.reply_test import Look, Resolved, answer


@dataclass(frozen=True)
class NoExecutor(Effect):
    pass


@dataclass(frozen=True)
class Stepped(Event, feature="keeper_answers_test"):
    pass


COUNTED = State().put(Count(1))
STEP = Outcome(COUNTED, (Resolve("sent"),), (Stepped(),), Done(1))
FAILING = {
    "no_text": Outcome[Done](State(), rejected=Rejected("kernel.no_text")),
    "no_executor": Outcome[Done](COUNTED, (NoExecutor(),)),
    "no_executor_to_wait_on": Outcome[Done](COUNTED, reply_on=NoExecutor()),
}
RAISED = [("kernel.no_text",), (NoExecutor,), (NoExecutor,)]
DEFECT = message("ritmelli.kernel", "kernel.defect")


@command(roles={Role.PC}, example={"outcome": "step"})
@dataclass(frozen=True)
class Give(Command):
    outcome: str

    def __post_init__(self) -> None:
        if self.outcome == "not_decoded":
            raise ValueError(self.outcome)

    def apply(self, _state: State, /) -> Outcome[Done]:
        return {**FAILING, "step": STEP}[self.outcome]


def failing(_state: State, event: Resolved, /) -> Outcome[Done]:
    return FAILING[event.of.ref]


def emptied(_state: State, _event: Stepped, /) -> Outcome[Done]:
    return Outcome(State())


@pytest.fixture
def hooked(monkeypatch: pytest.MonkeyPatch) -> list[BaseException]:
    errors: list[BaseException] = []

    def hook(_kind: object, error: BaseException, _trace: object, /) -> None:
        errors.append(error)

    monkeypatch.setattr(sys, "excepthook", hook)
    return errors


def test_a_command_whose_answer_raises_gets_a_defect_and_the_hook_gets_each_error_once(
    request: pytest.FixtureRequest, hooked: list[BaseException]
) -> None:
    keeper = started(request, kept(Registry({"give": Give}, (), {}), "sound", answer))
    asked = [
        keeper.submit("give", {"outcome": outcome}, Role.PC, "")
        for outcome in (*FAILING, "not_decoded")
    ]
    replies = [each.result(1) for each in asked]
    assert replies == [Reply(rev, None, DEFECT) for rev in (0, 1, 1, 1)]
    assert [error.args for error in hooked] == [*RAISED, ("not_decoded",)]


def test_a_reply_that_waits_gets_a_defect_when_the_outcome_of_its_reaction_raises(
    request: pytest.FixtureRequest, hooked: list[BaseException]
) -> None:
    registry = Registry({"look": Look}, (), {("reply_test", Resolved): failing})
    keeper = started(request, kept(registry, "general", answer))
    asked = [keeper.submit("look", {"ref": ref}, Role.PC, "") for ref in FAILING]
    replies = [each.result(1) for each in asked]
    assert replies == [Reply(rev, None, DEFECT) for rev in (0, 1, 1)]
    assert [error.args for error in hooked] == RAISED


def test_a_subscriber_that_raises_drops_nothing_else_of_its_step(
    request: pytest.FixtureRequest, hooked: list[BaseException]
) -> None:
    sent: SimpleQueue[str] = SimpleQueue()
    told: SimpleQueue[int] = SimpleQueue()

    def broken(now: Snapshot, /) -> None:
        raise RuntimeError(now.rev)

    registry = Registry({"give": Give}, (), {("keeper_answers_test", Stepped): emptied})
    keeper = kept(registry, "general", lambda effect, _: sent.put(effect.ref))
    keeper.subscribe(broken)
    keeper.subscribe(lambda now: told.put(now.rev))
    started(request, keeper)
    reply = keeper.submit("give", {"outcome": "step"}, Role.PC, "").result(1)
    assert reply == Reply(1, Done(1), None)
    assert sent.get(timeout=1) == "sent"
    assert [told.get(timeout=1), told.get(timeout=1)] == [1, 2]
    assert [error.args for error in hooked] == [(1,), (2,)]
