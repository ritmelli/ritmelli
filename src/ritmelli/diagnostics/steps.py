"""The steps: each command, event and effect the keeper ran, and each command it refused
before it ran or stopped waiting for, with no content. A step has its name, who asked,
how it ended, how long it took, and the fields whose type is closed, so a field that
comes later stays out unless its type lets it in."""

import threading
import time
from collections import deque
from dataclasses import fields
from functools import cache, partial
from inspect import getmembers
from itertools import islice
from typing import Any, get_type_hints

from ritmelli.diagnostics import calls
from ritmelli.diagnostics.calls import Record
from ritmelli.diagnostics.closed import closed
from ritmelli.kernel.roles import Role
from ritmelli.kernel.state import State

MOST_STEPS = 1000
QUIET = frozenset("Wait waveform DrawWaveform WaveformDrawn DownloadProgressed".split())


def _filled(told: Record, /) -> Record:
    return {name: value for name, value in told.items() if value is not None}


def _record(
    at: float,
    up: float,
    name: str,
    of: str | None,
    role: Role | None,
    result: str,
    took: float,
    held: dict[str, object],
    counted: int,
    /,
) -> Record:
    told = {
        "kind": "step",
        "opens": False,
        "name": name,
        "of": of,
        "role": role and role.value,
        "result": result,
        "ms": round(took * 1000, 1),
        "fields": _filled(held) or None,
        "counted": counted or None,
    }
    return calls.moment(at, up) | _filled(told)


@cache
def _closed_fields(kind: Any, /) -> tuple[str, ...]:
    """The names of the fields and of the properties of kind that a step has."""
    hints = get_type_hints(kind)
    typed = {each.name: hints[each.name] for each in fields(kind)}
    for name, made in getmembers(kind, lambda each: isinstance(each, property)):
        typed[name] = get_type_hints(made.fget).get("return")
    return tuple(name for name, hint in typed.items() if closed(hint))


def _only_waits(state: State, done: Any, /) -> bool:
    asked = {type(each).__name__ for each in done.effects}
    return asked == {"Wait"} and done.state is state and not done.events


class Recent:
    """The last MOST_STEPS steps. Each goes to the journal as it comes, in the same
    order. What repeats by itself and ends well is no step, only a count in the next
    one: the names in QUIET, and a Waited that only asks for another Wait."""

    def __init__(self) -> None:
        self._steps = deque[partial[Record]](maxlen=MOST_STEPS)
        self._counted = 0
        self._door = threading.Lock()

    def __call__(self, count: int, /) -> list[Record]:
        """From the oldest to the newest. Reads a copy: another thread may add a step
        meanwhile, and never waits for this one."""
        last = [*islice(reversed(self._steps.copy()), count)]
        return [step() for step in reversed(last)]

    def add(
        self,
        name: str,
        of: str | None,
        role: Role | None,
        given: tuple[Any, ...],
        began: float,
        done: Any,
        /,
    ) -> None:
        """`of` is the feature of a reaction, whose event comes after the state. `done`
        is what the work gave back, or the error it raised. What goes wrong in here
        never reaches who adds the step: it is a fault of its own."""
        took = time.perf_counter() - began
        result = "ok"
        try:
            if isinstance(done, Exception):
                result = "defect"
            elif done and done.rejected:
                result = done.rejected.key
            waits = name == "Waited" and result == "ok" and _only_waits(given[0], done)
            ran = given[0] if of is None else given[1]
            held = {each: getattr(ran, each) for each in _closed_fields(ran.__class__)}
            with self._door:
                if waits or (name in QUIET and result == "ok"):
                    self._counted += 1
                    return
                self._keep(name, of, role, result, took, held)
        except Exception as error:
            calls.fault(error, name)

    def refuse(self, name: str, role: Role, key: str, waited: float, /) -> None:
        """A command that ended in a refusal its apply did not give. When the apply ran,
        its own step, or its count for a name in QUIET, came before this one."""
        with self._door:
            self._keep(name, None, role, key, waited, {})

    def _keep(
        self,
        name: str,
        of: str | None,
        role: Role | None,
        result: str,
        took: float,
        held: dict[str, object],
        /,
    ) -> None:
        """Only with the door held."""
        counted, self._counted = self._counted, 0
        told = name, of, role, result, took, held, counted
        step = partial(_record, time.time(), time.monotonic(), *told)
        self._steps.append(step)
        calls.tell_later(step)


recent = Recent()
