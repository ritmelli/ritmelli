"""A process that died in native code, with no error of Python: in which module, a DLL
or an exe, and where in it. A module can belong to another program of the person, so
the caller names only one it knows. Here only the form of its texts is checked: one out
of form is `other`, with none of the numbers that would tell which it was."""

import re
from typing import LiteralString, NamedTuple

from ritmelli.diagnostics.calls import tell

FORMS = {
    "module": re.compile(r"[A-Za-z0-9_.-]+\.[A-Za-z]{3}"),
    "version": re.compile(r"[0-9]+(\.[0-9]+)*"),
    "debug_id": re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}-[0-9a-f]+"),
}
TELLS_THE_MODULE = frozenset(("offset", "size", "stamp"))


class Module(NamedTuple):
    name: str
    version: str
    debug_id: str | None


def _named(module: Module, /) -> dict[str, str]:
    texts = {"module": module.name, "version": module.version}
    if module.debug_id is not None:
        texts["debug_id"] = module.debug_id
    fit = all(FORMS[name].fullmatch(text) for name, text in texts.items())
    return texts if fit else {}


def crash(
    process: LiteralString,
    module: Module | None,
    /,
    *,
    opens: bool,
    **numbers: float,
) -> None:
    named = _named(module) if module else {}
    if not named:
        named = {"module": "other"}
        numbers = {n: v for n, v in numbers.items() if n not in TELLS_THE_MODULE}
    record = {"kind": "crash", "opens": opens, "process": process, "numbers": numbers}
    tell(record | named)
