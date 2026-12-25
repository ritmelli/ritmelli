"""The --source mode: one source runs in a child process, so the app never imports its
libraries. The app writes one request per line, in UTF-8: {"id": n, "op": name, ...}.
The child answers each with one last line of the same id, {"id": n, "result": value} or
{"id": n, "error": text, "keep": bool}, and an op may write {"id": n, "progress": f}
lines before it, f from 0 to 1. An op the source lacks keeps the child. For an exception
of an op, or a result json.dumps refuses, the said of the source gives the text and the
keep. Each line is json.dumps, in ASCII, and only this module writes to stdout: a print
of the source goes to stderr. The child exits with 0 when its input closes, or right
after a "keep": false line."""

import contextlib
import importlib
import io
import json
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any, TextIO

from ritmelli.diagnostics import fault

UNKNOWN = 2
MISREAD = (LookupError, TypeError, AttributeError)
Answer = Callable[[Mapping[str, Any], Callable[[float], None]], object]
Said = Callable[[Exception], tuple[str, bool]]


def argv(name: str) -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "--source", name]
    return [sys.executable, "-m", "ritmelli.app", "--source", name]


def _write(out: TextIO, line: dict[str, Any]) -> None:
    print(json.dumps(line), file=out, flush=True)


def _answer(
    answers: Mapping[str, Answer], said: Said, request: dict[str, Any], out: TextIO
) -> bool:
    op = request["op"]
    if op not in answers:
        _write(
            out, {"id": request["id"], "error": f"unknown request: {op}", "keep": True}
        )
        return True

    def progress(done: float) -> None:
        _write(out, {"id": request["id"], "progress": done})

    try:
        _write(out, {"id": request["id"], "result": answers[op](request, progress)})
    except Exception as error:
        text, keep = said(error)
        fault(error, op, expected=not isinstance(error, MISREAD))
        _write(out, {"id": request["id"], "error": text, "keep": keep})
        return keep
    return True


def serve(
    answers: Mapping[str, Answer], said: Said, lines: Iterable[str], out: TextIO
) -> None:
    for line in lines:
        if not _answer(answers, said, json.loads(line), out):
            return


def main(args: Sequence[str]) -> int:
    if len(args) != 1 or sys.stdin is None:
        return UNKNOWN
    try:
        source = importlib.import_module(f"ritmelli.sources.{args[0]}.source")
    except ModuleNotFoundError:
        print(f"no source named {args[0]}", file=sys.stderr)
        return UNKNOWN
    lines = io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8")
    out = sys.stdout
    with contextlib.redirect_stdout(sys.stderr):
        serve(source.ANSWERS, source.said, lines, out)
    return 0
