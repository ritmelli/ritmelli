import sys
import threading
import warnings
from collections.abc import Callable, Mapping
from concurrent.futures import Future
from functools import partial
from queue import SimpleQueue
from typing import Any, NamedTuple, get_type_hints

from ritmelli.kernel.codec import Json, decode
from ritmelli.kernel.command import Outcome, Registry, Rejected, Result
from ritmelli.kernel.effect import THREADS, Effect, Emit, Event, Executor
from ritmelli.kernel.message import Message, message
from ritmelli.kernel.reply import Replies, expire, finish
from ritmelli.kernel.roles import Role
from ritmelli.kernel.state import State

type Line = SimpleQueue[Callable[[], None] | None]

ASKS_OUTSIDE = "sources"


class Snapshot(NamedTuple):
    rev: int
    state: State


class Reply(NamedTuple):
    rev: int
    result: Result | None
    error: Message | None


class UnawaitedEffect(UserWarning):
    pass


def _ran(job: Callable[[], None]) -> bool:
    try:
        job()
    except Exception as error:
        sys.excepthook(type(error), error, error.__traceback__)
        return False
    return True


def _drain(line: Line) -> None:
    while (job := line.get()) is not None:
        _ran(job)


def _said(refused: Rejected, module: str) -> Message:
    owner = "ritmelli.kernel" if refused.key.startswith("kernel.") else module
    return message(owner, refused.key, **refused.params)


class Keeper:
    def __init__(
        self,
        registry: Registry,
        executors: Mapping[type[Effect], Executor],
        state: State,
        /,
    ) -> None:
        defaults = {kind: kind() for kind in registry.slices}
        self._registry = registry
        self._executors = executors
        self._now = Snapshot(0, State({**defaults, **state.slices}))
        self._inbox: Line = SimpleQueue()
        self._rails: dict[str, Line] = {rail: SimpleQueue() for rail in THREADS}
        self._lines = [
            self._rails[r] for r, count in THREADS.items() for _ in range(count)
        ]
        self._threads: list[threading.Thread] = []
        self._subscribers: dict[object, Callable[[Snapshot], None]] = {}
        self._emitted: dict[int, tuple[Effect, str]] = {}
        self._lanes: dict[str, Effect] = {}
        self._replies = Replies[Reply]()
        self._awaited = {
            (feature, get_type_hints(event)["of"])
            for feature, event in registry.reactions
            if event.feature is None
        }
        self._answered = {effect for _, effect in self._awaited}
        self._unawaited: list[str] = []

    def start(self) -> None:
        for line in (self._inbox, *self._lines):
            thread = threading.Thread(target=_drain, args=(line,), daemon=True)
            if line is not self._rails[ASKS_OUTSIDE]:
                self._threads.append(thread)
            thread.start()

    def stop(self) -> None:
        """Drains the inbox and waits for the rails to finish their work.
        A queued effect whose lane moved on is skipped even during shutdown.
        Only the rail that asks the outside is not waited for: its answer would reach
        nobody."""
        self._inbox.put(self._end_rails)
        self._inbox.put(None)
        for thread in self._threads:
            thread.join()
        missed, self._unawaited = self._unawaited, []
        for note in missed:
            warnings.warn(note, UnawaitedEffect, stacklevel=2)

    def _end_rails(self) -> None:
        for line in self._lines:
            line.put(None)

    def submit(
        self, name: str, args: Mapping[str, Json], role: Role, request_id: str, /
    ) -> Future[Reply]:
        reply: Future[Reply] = Future()
        reply.set_running_or_notify_cancel()
        work = partial(self._answer, name, args, role, request_id, reply)
        self._inbox.put(partial(self._answering, reply, work))
        return reply

    def snapshot(self) -> Snapshot:
        return self._now

    def subscribe(self, callback: Callable[[Snapshot], None], /) -> Callable[[], None]:
        key = object()
        self._subscribers[key] = callback
        return partial(self._subscribers.__delitem__, key)

    def post(self, event: Event, /) -> None:
        self._inbox.put(partial(self._arrive, event))

    def _answering(self, reply: Future[Reply] | None, work: Callable[[], None]) -> None:
        if not _ran(work):
            said = message("ritmelli.kernel", "kernel.defect")
            finish(reply, Reply(self._now.rev, None, said))

    def _answer(
        self,
        name: str,
        args: Mapping[str, Json],
        role: Role,
        request_id: str,
        reply: Future[Reply],
    ) -> None:
        if self._replies.joined(role, request_id, reply):
            return
        module = "ritmelli.kernel"
        if (kind := self._registry.commands.get(name)) is None:
            done = Rejected("kernel.unknown_command", name=name)
        elif role not in kind.ROLES:
            done = Rejected("kernel.not_allowed")
        elif (apply := getattr(kind, "apply", None)) is None:
            done = Rejected("kernel.not_implemented", name=name)
        elif isinstance(command := decode(kind, args), Rejected):
            done = command
        else:
            module = kind.__module__
            done = self._settle(module.split(".")[2], partial(apply, command))
            if not isinstance(done, Rejected) and done.reply_on is not None:
                late = partial(self._inbox.put, partial(self._expire, reply))
                expire(reply, kind.TIMEOUT, late)
        self._close(done, module, reply)

    def _close(
        self, done: Outcome[Any] | Rejected, module: str, reply: Future[Reply]
    ) -> None:
        if isinstance(done, Rejected):
            done = Outcome[Any](self._now.state, rejected=done)
        if done.reply_on is not None:
            self._replies.wait(done.reply_on, reply)
        else:
            error = done.rejected and _said(done.rejected, module)
            finish(reply, Reply(self._now.rev, done.result, error))

    def _expire(self, reply: Future[Reply]) -> None:
        said = message("ritmelli.kernel", "kernel.timeout")
        finish(reply, Reply(self._now.rev, None, said))

    def _fail(self, effect: object, said: Message) -> None:
        finish(self._replies.take(effect), Reply(self._now.rev, None, said))

    def _settle(
        self, feature: str, work: Callable[..., Outcome[Any]], *args: object
    ) -> Outcome[Any] | Rejected:
        try:
            done = work(self._now.state, *args)
        except Exception:
            return Rejected("kernel.defect")
        if done.state != self._now.state:
            self._now = Snapshot(self._now.rev + 1, done.state)
            for subscriber in tuple(self._subscribers.values()):
                _ran(partial(subscriber, self._now))
        for effect in filter(None, (*done.effects, done.reply_on)):
            self._send(feature, effect)
        for event in done.events:
            self.post(event)
        return done

    def _send(self, feature: str, effect: Effect) -> None:
        if effect.lane is not None:
            superseded = message("ritmelli.kernel", "kernel.superseded")
            previous = self._lanes.get(effect.lane)
            self._lanes[effect.lane] = effect
            self._emitted.pop(id(previous), None)
            self._fail(previous, superseded)
        if (feature, type(effect)) in self._awaited:
            self._emitted[id(effect)] = (effect, feature)
        elif type(effect) in self._answered:
            note = (
                f"{feature} sent {type(effect).__name__} with no reaction to its answer"
            )
            if note not in self._unawaited:
                self._unawaited.append(note)
        executor = self._executors[type(effect)]
        if executor.rail == "sound":
            _ran(partial(self._run, executor.run, effect))
        else:
            self._rails[executor.rail].put(partial(self._run, executor.run, effect))

    def _superseded(self, effect: object) -> bool:
        lane = getattr(effect, "lane", None)
        return lane is not None and self._lanes.get(lane) is not effect

    def _run(self, run: Callable[[Any, Emit], None], effect: Effect) -> None:
        try:
            if self._superseded(effect):
                return
            run(effect, self.post)
        except Exception as error:
            reason = f"{type(effect).__name__}: {error!r}"
            said = message("ritmelli.kernel", "kernel.effect_failed", detail=reason)
            self._inbox.put(partial(self._fail, effect, said))
            print(said.text, file=sys.stderr)

    def _arrive(self, event: Event) -> None:
        of = getattr(event, "of", None)
        emitter = self._emitted.pop(id(of), (None, ""))[1]
        if self._superseded(of):
            return
        reply = self._replies.take(of)
        feature = event.feature or emitter
        self._answering(reply, partial(self._react, feature, event, reply))

    def _react(self, feature: str, event: Event, reply: Future[Reply] | None) -> None:
        react = self._registry.reactions.get((feature, type(event)))
        if react is not None:
            done = self._settle(feature, react, event)
            if reply is not None:
                self._close(done, react.__module__, reply)
        elif reply is not None:
            self._close(Rejected("kernel.defect"), "ritmelli.kernel", reply)
