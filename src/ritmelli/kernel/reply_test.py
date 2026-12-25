import sys
import threading
from dataclasses import dataclass
from functools import partial
from queue import SimpleQueue

import pytest

from ritmelli.kernel import (
    Command,
    Constant,
    Emit,
    Event,
    Outcome,
    Result,
    Role,
    State,
    command,
)
from ritmelli.kernel.command import Registry
from ritmelli.kernel.keeper import Reply
from ritmelli.kernel.keeper_test import Count, Resolve, kept, started
from ritmelli.kernel.message import message


@dataclass(frozen=True)
class Resolved(Event):
    of: Resolve
    stream: str


@dataclass(frozen=True)
class Unheard(Event):
    of: Resolve


@dataclass(frozen=True)
class Heard(Result):
    stream: str


@command(roles={Role.PC}, example={"ref": "x"})
@dataclass(frozen=True)
class Look(Command):
    ref: str

    def apply(self, state: State, /) -> Outcome[Heard]:
        return Outcome(state, reply_on=Resolve(self.ref))


@command(roles={Role.PC}, example={})
@dataclass(frozen=True)
class Slow(Command):
    TIMEOUT = Constant(0.05, "s", why="A planted wait that ends before the effect.")

    def apply(self, state: State, /) -> Outcome[Heard]:
        return Outcome(state, reply_on=Resolve("late"))


def heard(state: State, event: Resolved, /) -> Outcome[Heard]:
    if event.of.ref in ("twice", "late"):
        return Outcome(state.put(Count(1)), reply_on=Resolve("again"))
    return Outcome(state, result=Heard(event.stream))


def answer(effect: Resolve, emit: Emit, /) -> None:
    emit(Resolved(effect, f"stream:{effect.ref}"))


def held(release: threading.Event, effect: Resolve, emit: Emit, /) -> None:
    release.wait(1)
    answer(effect, emit)


LOOK = Registry({"look": Look, "slow": Slow}, (), {("reply_test", Resolved): heard})


def test_a_reply_waits_for_the_end_of_its_chain_and_its_timer_ends_with_it(
    request: pytest.FixtureRequest,
) -> None:
    release = threading.Event()
    keeper = started(request, kept(LOOK, "general", partial(held, release)))
    before = set(threading.enumerate())
    reply = keeper.submit("look", {"ref": "twice"}, Role.PC, "")
    keeper.submit("nope", {}, Role.PC, "").result(1)
    new = set(threading.enumerate()) - before
    [timer] = [each for each in new if isinstance(each, threading.Timer)]
    release.set()
    assert reply.result(1) == Reply(1, Heard("stream:again"), None)
    timer.join(1)
    assert not timer.is_alive()


def test_two_equal_effects_each_bring_the_reply_of_their_own_call(
    request: pytest.FixtureRequest,
) -> None:
    sent: SimpleQueue[Resolve] = SimpleQueue()
    keeper = started(request, kept(LOOK, "sound", lambda effect, _: sent.put(effect)))
    first = keeper.submit("look", {"ref": "x"}, Role.PC, "")
    second = keeper.submit("look", {"ref": "x"}, Role.PC, "")
    effects = [sent.get(timeout=1), sent.get(timeout=1)]
    keeper.post(Resolved(effects[1], "second"))
    keeper.post(Resolved(effects[0], "first"))
    assert [first.result(1), second.result(1)] == [
        Reply(0, Heard("first"), None),
        Reply(0, Heard("second"), None),
    ]


@pytest.mark.parametrize("rail", ["general", "sound"])
def test_with_stderr_on_a_full_disk_a_failed_effect_or_an_unheard_event_ends_its_reply(
    rail: str, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    def full(_text: str, /) -> int:
        raise OSError(28, "No space left on device")

    def fail(effect: Resolve, emit: Emit, /) -> None:
        if effect.ref == "x":
            raise RuntimeError(effect.ref)
        emit(Unheard(effect))

    monkeypatch.setattr(sys.stderr, "write", full)
    keeper = started(request, kept(LOOK, rail, fail))
    reason = "Resolve: RuntimeError('x')"
    said = message("ritmelli.kernel", "kernel.effect_failed", detail=reason)
    asked = [keeper.submit("look", {"ref": ref}, Role.PC, "") for ref in "xy"]
    assert [each.result(1) for each in asked] == [
        Reply(0, None, said),
        Reply(0, None, message("ritmelli.kernel", "kernel.defect")),
    ]


def test_past_its_timeout_a_reply_ends_and_the_late_event_still_changes_the_state(
    request: pytest.FixtureRequest,
) -> None:
    release = threading.Event()
    keeper = started(request, kept(LOOK, "general", partial(held, release)))
    reply = keeper.submit("slow", {}, Role.PC, "")
    timeout = message("ritmelli.kernel", "kernel.timeout")
    assert reply.result(1) == Reply(0, None, timeout)
    release.set()
    after = keeper.submit("look", {"ref": "x"}, Role.PC, "").result(1)
    assert after == Reply(1, Heard("stream:x"), None)
