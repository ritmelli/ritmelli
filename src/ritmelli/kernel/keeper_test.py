import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from queue import SimpleQueue

import pytest

from ritmelli.kernel import Command, Effect, Emit, Outcome, Role, State, command
from ritmelli.kernel.command import Registry
from ritmelli.kernel.command_test import Done
from ritmelli.kernel.effect import THREADS, Executor
from ritmelli.kernel.keeper import Keeper, Reply, Snapshot
from ritmelli.kernel.message import message
from ritmelli.testing_test import NEEDS, VOLUME, volume


@dataclass(frozen=True)
class Count:
    n: int = 0


@dataclass(frozen=True)
class Heard:
    names: tuple[str, ...] = ()


@dataclass(frozen=True)
class Resolve(Effect):
    ref: str


@command(roles={Role.PC}, example={"n": 1})
@dataclass(frozen=True)
class Set(Command):
    n: int

    def apply(self, state: State, /) -> Outcome[Done]:
        effects = (Resolve("first"), Resolve("second"))
        return Outcome(state.put(Count(self.n)), effects, result=Done(self.n))


@command(roles={Role.PC}, example=None)
@dataclass(frozen=True)
class PlayQueued(Command):
    qid: str


@command(roles={Role.PC}, example={})
@dataclass(frozen=True)
class Boom(Command):
    def apply(self, state: State, /) -> Outcome[Done]:
        raise RuntimeError(state)


def refuse(effect: Resolve, _emit: Emit, /) -> None:
    raise RuntimeError(effect.ref)


def kept(registry: Registry, rail: str, run: Callable[[Resolve, Emit], None]) -> Keeper:
    return Keeper(registry, {Resolve: Executor(Resolve, rail, run)}, State())


def started(request: pytest.FixtureRequest, keeper: Keeper) -> Keeper:
    request.addfinalizer(keeper.stop)
    keeper.start()
    return keeper


def test_the_reply_comes_before_the_effects_end_and_storage_keeps_their_order(
    request: pytest.FixtureRequest,
) -> None:
    release = threading.Event()
    saved: SimpleQueue[str] = SimpleQueue()

    def save(effect: Resolve, _emit: Emit, /) -> None:
        release.wait(1)
        saved.put(effect.ref)

    keeper = started(request, kept(Registry({"set": Set}, (), {}), "storage", save))
    keeper.submit("set", {"n": 1}, Role.PC, "").result(1)
    release.set()
    assert [saved.get(timeout=1), saved.get(timeout=1)] == ["first", "second"]


def test_each_failure_gets_its_refusal_in_order_or_a_stderr_line_and_the_keeper_goes_on(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    capsys: pytest.CaptureFixture[str],
) -> None:
    mix = volume(tmp_path, monkeypatch, "planted_keeper", VOLUME.replace("KEY", NEEDS))
    named = {"boom": Boom, "play_queued": PlayQueued, "set": Set, "volume": mix.Volume}
    keeper = started(request, kept(Registry(named, (), {}), "sound", refuse))
    asked = [
        keeper.submit("nope", {}, Role.PC, ""),
        keeper.submit("play_queued", {}, Role.PHONE, ""),
        keeper.submit("play_queued", {}, Role.PC, ""),
        keeper.submit("volume", {"m": 1}, Role.PC, ""),
        keeper.submit("volume", {}, Role.PC, ""),
        keeper.submit("boom", {}, Role.PC, ""),
        keeper.submit("set", {"n": 1}, Role.PC, ""),
    ]
    kernel = partial(message, "ritmelli.kernel")
    needs = message(mix.__name__, "volume.needs_level_or_step", name="volume")
    unknown = kernel("kernel.bad_argument.reason.is_unknown")
    assert [each.result(1) for each in asked] == [
        Reply(0, None, kernel("kernel.unknown_command", name="nope")),
        Reply(0, None, kernel("kernel.not_allowed")),
        Reply(0, None, kernel("kernel.not_implemented", name="play_queued")),
        Reply(0, None, kernel("kernel.bad_argument", name="m", reason=unknown)),
        Reply(0, None, needs),
        Reply(0, None, kernel("kernel.defect")),
        Reply(1, Done(1), None),
    ]
    assert capsys.readouterr().err.splitlines() == [
        "An effect failed: Resolve: RuntimeError('first').",
        "An effect failed: Resolve: RuntimeError('second').",
    ]


def test_an_effect_that_fails_with_the_disk_of_stderr_full_leaves_its_rail_running(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    saved: SimpleQueue[str] = SimpleQueue()

    def full(_text: str, /) -> int:
        raise OSError(28, "No space left on device")

    def save(effect: Resolve, emit: Emit, /) -> None:
        if effect.ref == "first":
            refuse(effect, emit)
        saved.put(effect.ref)

    monkeypatch.setattr(sys.stderr, "write", full)
    keeper = started(request, kept(Registry({"set": Set}, (), {}), "storage", save))
    keeper.submit("set", {"n": 1}, Role.PC, "")
    assert saved.get(timeout=1) == "second"


def test_a_caller_can_cancel_its_subscription_but_not_its_reply(
    request: pytest.FixtureRequest,
) -> None:
    keeper = kept(Registry({"set": Set}, (), {}), "storage", lambda _, __: None)
    stays: list[Snapshot] = []
    leaves: list[Snapshot] = []
    keeper.subscribe(stays.append)
    cancel = keeper.subscribe(leaves.append)
    first = keeper.submit("set", {"n": 1}, Role.PC, "")
    assert not first.cancel()
    started(request, keeper)
    first.result(1)
    cancel()
    keeper.submit("set", {"n": 2}, Role.PC, "").result(1)
    assert ([now.rev for now in stays], [now.rev for now in leaves]) == ([1, 2], [1])


def test_a_keeper_starts_from_its_state_and_stop_ends_its_daemon_threads(
    request: pytest.FixtureRequest,
) -> None:
    keeper = Keeper(Registry({}, (Count, Heard), {}), {}, State().put(Count(5)))
    first = keeper.snapshot()
    before = set(threading.enumerate())
    started(request, keeper)
    ours = set(threading.enumerate()) - before
    keeper.stop()
    assert first == Snapshot(0, State({Count: Count(5), Heard: Heard()}))
    assert len(ours) == 1 + sum(THREADS.values())
    assert all(thread.daemon and not thread.is_alive() for thread in ours)
