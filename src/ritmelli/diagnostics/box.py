"""Each apply, reaction and executor, wrapped from outside the kernel. What raises there
goes to kept as a fault with its lines, and its stack to stderr unless kept leaves that
fault out; then it goes on to the keeper, which answers as with no wrapper. The emit
goes in as it came: an executor finds its keeper by it. running holds, by thread, the
job each one runs now."""

import contextlib
import itertools
import threading
import traceback
from collections.abc import Callable, Mapping
from functools import wraps
from typing import Any, NamedTuple

from ritmelli.diagnostics.calls import described, kept
from ritmelli.kernel.command import Command, Registry
from ritmelli.kernel.effect import Effect, Executor


class Job(NamedTuple):
    number: int
    rail: str
    name: str
    thread: int


running: dict[int, Job] = {}
_numbers = itertools.count()


def _around(rail: str, name: str, work: Callable[..., Any], /) -> Callable[..., Any]:
    @wraps(work)
    def run(*given: Any) -> Any:
        thread = threading.get_ident()
        running[thread] = Job(next(_numbers), rail, name, thread)
        try:
            return work(*given)
        except Exception as error:
            with contextlib.suppress(Exception):
                error.__traceback__ = (
                    error.__traceback__ and error.__traceback__.tb_next
                )
                if kept(described(error, name)):
                    traceback.print_exception(error)
            raise
        finally:
            del running[thread]

    return run


def _command(name: str, kind: type[Command], /) -> type[Command]:
    apply = getattr(kind, "apply", None)
    if apply is None:
        return kind
    body = {"apply": _around("box", name, apply), "__module__": kind.__module__}
    return type(kind.__name__, (kind,), body)


def boxed(registry: Registry, /) -> Registry:
    commands = {name: _command(name, kind) for name, kind in registry.commands.items()}
    reactions = {
        (feature, event): _around("box", event.__name__, react)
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
