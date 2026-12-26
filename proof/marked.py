"""Opens the app of the tree in PYTHONPATH with no change to its code, but writes down when diagnostics.ended returned and when the journal wrote the end line. PROOF_BURST records are told right before."""

import atexit
import json
import os
import sys
import time
from pathlib import Path

from ritmelli import app, diagnostics
from ritmelli.diagnostics.journal import Journal

marks: dict[str, float] = {}
told, append = diagnostics.ended, Journal._append


def ended(cause: str, /) -> None:
    for number in range(int(os.environ["PROOF_BURST"])):
        diagnostics.reason("proof.burst", number=number)
    told(cause)
    marks.setdefault("returned", time.perf_counter())


def appended(self: Journal, line: bytes, /) -> None:
    append(self, line)
    if b'"kind": "end"' in line:
        marks["written"] = time.perf_counter()


def written() -> None:
    draft = Path(os.environ["LOCALAPPDATA"]).parent
    (draft / "marks.json").write_text(json.dumps(marks), "utf-8")


atexit.register(written)
diagnostics.ended, Journal._append = ended, appended
sys.exit(app.main([]))
