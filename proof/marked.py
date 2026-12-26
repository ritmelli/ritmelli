"""Opens the app of the tree in PYTHONPATH with no change to its code, but writes down when diagnostics.ended returned and when the journal wrote the end line. PROOF_BURST records are told right before. It also keeps when each write and each utime of the journal began and ended, to show where the time goes."""

import atexit
import json
import os
import sys
import time
from pathlib import Path

from ritmelli import app, diagnostics
from ritmelli.diagnostics.journal import Journal

marks: dict[str, float] = {}
writes: list[tuple[float, float]] = []
touches: list[tuple[float, float]] = []
told, append, utime = diagnostics.ended, Journal._append, os.utime


def ended(cause: str, /) -> None:
    for number in range(int(os.environ["PROOF_BURST"])):
        diagnostics.reason("proof.burst", number=number)
    told(cause)
    marks.setdefault("returned", time.perf_counter())


def appended(self: Journal, line: bytes, /) -> None:
    began = time.perf_counter()
    append(self, line)
    writes.append((began, time.perf_counter()))
    if b'"kind": "end"' in line:
        marks["written"] = time.perf_counter()


def touched(path, *given, **named) -> None:
    began = time.perf_counter()
    utime(path, *given, **named)
    if str(path).endswith("diagnostics.jsonl"):
        touches.append((began, time.perf_counter()))


def written() -> None:
    draft = Path(os.environ["LOCALAPPDATA"]).parent
    (draft / "marks.json").write_text(json.dumps({**marks, "writes": writes, "touches": touches}), "utf-8")


atexit.register(written)
diagnostics.ended, Journal._append, os.utime = ended, appended, touched
sys.exit(app.main([]))
