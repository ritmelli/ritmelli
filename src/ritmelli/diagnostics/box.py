"""Each apply, reaction and executor, wrapped from outside the kernel. As each ends,
recent keeps it as a step or only counts it. What raises there also goes to kept as a
fault with its lines, and its stack to stderr unless kept leaves that fault out; then it
goes on to the keeper, which answers as with no wrapper. The emit goes in as it came: an
executor finds its keeper by it. running holds, by thread, the job each one runs now."""

import contextlib
import itertools
import threading
import time
import traceback
from collections.abc import Callable, Mapping
from functools import wraps
from typing import Any, NamedTuple, override

from ritmelli.diagnostics import steps
from ritmelli.diagnostics.calls import described, kept
from ritmelli.kernel.command import Command, Registry
from ritmelli.kernel.effect import Effect, Executor
from ritmelli.kernel.roles import Role


class Job(NamedTuple):
    number: int
    rail: str
    name: str
    thread: int


running: dict[int, Job] = {}
_numbers = itertools.count()


class Asked(frozenset[Role]):
    """The roles of a command, which remember the one that asked last. The keeper looks
    a role up here right before it runs the command, on the same thread."""

    last: Any = None

    @override
    def __contains__(self, role: object, /) -> bool:
        self.last = role
        return super().__contains__(role)


def _around(
    rail: str,
    name: str,
    work: Callable[..., Any],
    /,
    of: str | None = None,
    roles: Asked | None = None,
) -> Callable[..., Any]:
    def ended(given: tuple[Any, ...], began: float, done: Any, /) -> None:
        role = None if roles is None else roles.last
        steps.recent.add(name, of, role, given, began, done)

    @wraps(work)
    def run(*given: Any) -> Any:
        thread = threading.get_ident()
        running[thread] = Job(next(_numbers), rail, name, thread)
        began = time.perf_counter()
        try:
            done = work(*given)
        except Exception as error:
            ended(given, began, error)
            with contextlib.suppress(Exception):
                error.__traceback__ = (
                    error.__traceback__ and error.__traceback__.tb_next
                )
                if kept(described(error, name)):
                    traceback.print_exception(error)
            raise
        else:
            ended(given, began, done)
            return done
        finally:
            del running[thread]

    return run


def _command(name: str, kind: type[Command], /) -> type[Command]:
    apply = getattr(kind, "apply", None)
    if apply is None:
        return kind
    roles = Asked(kind.ROLES)
    body = {
        "apply": _around("box", name, apply, roles=roles),
        "ROLES": roles,
        "__module__": kind.__module__,
    }
    return type(kind.__name__, (kind,), body)


def boxed(registry: Registry, /) -> Registry:
    commands = {name: _command(name, kind) for name, kind in registry.commands.items()}
    reactions = {
        (feature, event): _around("box", event.__name__, react, of=feature)
        for (feature, event), react in registry.reactions.items()
    }
    return registry._replace(commands=commands, reactions=reactions)


def railed(
    executors: Mapping[type[Effect], Executor], /
) -> dict[type[Effect], Executor]:
    return {
        effect: each._replace(run=_around(each.rail, effect.__name__, each.run))
        for effect, each in executors.items()
    }
