"""The items on the app run from the source by pythonw, so with run.log and run.err. The trees are the commits themselves."""

import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from drive import GPU, RENDERER, UTILITY, closed_while_it_starts, finish, killed, no_runtime, normal_shape, planted, run, say

HEAD = "33631db2426f15b3824f7bd9de3e28e1c49fc912"
BASE = "dd3ca3258587145dd6ae39af36f940e6dc1f66f9"
WINDOW = "src/ritmelli/ports/window/run.py"
RAISES = (
    ("def _listed(", 'def planted() -> None:\n    raise RuntimeError("planted in started, with a private word")\n\n\ndef _listed('),
    ("        tell(bool(undos))\n", "        tell(bool(undos))\n        planted()\n"),
)
pythonw = str(Path(sys.executable).with_name("pythonw.exe"))
app = [pythonw, "-m", "ritmelli.app"]


def git(*what: str, cwd: Path | None = None) -> str:
    return subprocess.run(["git", *what], cwd=cwd, check=True, capture_output=True, encoding="utf-8").stdout.strip()


def tree(name: str, commit: str) -> Path:
    where = Path(os.environ["RUNNER_TEMP"]) / f"tree-{name}"
    git("worktree", "add", "--detach", str(where), commit)
    say(name, git("rev-parse", "HEAD", cwd=where), "changed:", git("status", "--short", cwd=where) or "nothing")
    return where


def with_plant(name: str, path: str, *swaps: tuple[str, str]) -> Path:
    where = tree(name, HEAD)
    file = where / path
    text = file.read_text("utf-8")
    for old, new in swaps:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    file.write_text(text, "utf-8", newline="\n")
    print(git("diff", cwd=where), flush=True)
    return where


git("fetch", "-q", "--depth=1", "origin", HEAD, BASE)
head, base = tree("head", HEAD), tree("base", BASE)
abort_told = with_plant(
    "abort-told",
    WINDOW,
    ('        if error.HResult & DWORD_MAX != E_ABORT:\n            diagnostics.fault(error, "window.started")\n', '        diagnostics.fault(error, "window.started")\n'),
)
guarded = with_plant("guarded", WINDOW, *RAISES)
bare = with_plant("bare", WINDOW, *RAISES, ('    @_recorded("window.started")\n', ""))

shape = run("the ordinary run, head", normal_shape, "the ordinary run, head", app, head) or {}
run("item 3, head", killed, "item 3, head", app, head, False, RENDERER)
run("item 3, base", killed, "item 3, base", app, base, True, RENDERER)
run("item 4, and then native code in the renderer, head", killed, "item 4, head", app, head, False, GPU)
run("item 5, head", killed, "item 5, head", app, head, False, UTILITY)
run("item 6, with the guard", planted, "item 6, the plant with the guard", app, guarded, True)
run("item 6, without the guard", planted, "item 6, the plant without the guard", app, bare, False)
run("item 7, head", no_runtime, "item 7, head", app, head, False, shape, late=True)
run("item 7, base", no_runtime, "item 7, base", app, base, True, shape, late=True)
run("item 7, head, once more after the base", no_runtime, "item 7, head, once more", app, head, False, shape, late=True)
for turn in range(5):
    run(f"item 8, head, {turn + 1} of 5", closed_while_it_starts, "item 8, head", app, head)
for turn in range(5):
    run(f"item 8, E_ABORT told, {turn + 1} of 5", closed_while_it_starts, "item 8, E_ABORT told", app, abort_told, told_as_fault=True)
for after in (0.05, 0.1, 0.2, 0.3, 0.6, 1.2):
    run(f"beyond the card, closed {after} s after the window shows, head", closed_while_it_starts, "beyond the card, head", app, head, after=after)
run("the known limit, no runtime, head", no_runtime, "the known limit, head", app, head, False, shape, unheard=True)
run("the known limit, no runtime, base", no_runtime, "the known limit, base", app, base, True, shape, unheard=True)
finish()
