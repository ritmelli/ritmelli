"""The items that measure the time, compare the head with its base or plant a change, on the app run from the source by pythonw, so with run.log and run.err. The trees are the commits themselves."""

import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from drive import LOGOFF, NATIVE, by_the_x, by_the_x_of_the_page, cancelled, closed_while_it_starts, ended, finish, killed, no_runtime, normal_shape, planted, run, say, slower, timed

HEAD = "c9e54a8d47b850b16392f67172c9efcb1c2586f4"
BASE = "dd3ca3258587145dd6ae39af36f940e6dc1f66f9"
WINDOW, JOURNAL = "src/ritmelli/ports/window/run.py", "src/ritmelli/diagnostics/journal.py"
RAISES = (
    ("def _follow(", 'def planted() -> None:\n    raise RuntimeError("planted in started, with a private word")\n\n\ndef _follow('),
    ("        tell(bool(undos))\n", "        tell(bool(undos))\n        planted()\n"),
)
pythonw = str(Path(sys.executable).with_name("pythonw.exe"))
app = [pythonw, "-m", "ritmelli.app"]
marked, debugged, ordered = ([pythonw, str(Path(__file__).with_name(name).resolve())] for name in ("marked.py", "debugged.py", "ordered.py"))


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
paused = with_plant("paused", JOURNAL, ("            if self._open and not count % SLICE:\n", "            if not count % SLICE:\n"))
abort_told = with_plant(
    "abort-told",
    WINDOW,
    ('        if error.HResult & DWORD_MAX != E_ABORT:\n            diagnostics.fault(error, "window.started")\n', '        diagnostics.fault(error, "window.started")\n'),
)
guarded = with_plant("guarded", WINDOW, *RAISES)
bare = with_plant("bare", WINDOW, *RAISES, ('    @_recorded("window.started")\n', ""))

shape = run("the ordinary run, head", normal_shape, "head", app, head) or {}
run("item 2, head", killed, "head", app, head, False)
run("item 2, the graphics process and native code, head", killed, "head", app, head, False, NATIVE)
run("item 2, base", killed, "base", app, base, True)
run("item 3, head", ended, "head", app, head, False)
run("item 3, signing out, head", ended, "head", app, head, False, LOGOFF)
run("item 3, base", ended, "base", app, base, True)
run("item 3, the time to the disk, 10 closes, head", timed, "item 3, head", marked, head, 0, 10)
plain = run("item 3, the time to the disk after 200 records, 20 closes, head", timed, "item 3, head", marked, head, 200, 20)
late = run("item 3, the pause back, 20 closes after 200 records", timed, "item 3, the pause back", marked, paused, 200, 20, plant=True)
run("item 3, the pause back is slower", slower, plain, late)
run("item 4, head", cancelled, "head", app, head)
run("item 5, the X of Windows, head", by_the_x, "item 5, head", app, head)
run("item 5, the X of the page, head", by_the_x_of_the_page, "head", debugged, head)
run("item 6, with the guard", planted, "the plant with the guard", app, guarded, True)
run("item 6, without the guard", planted, "the plant without the guard", app, bare, False)
run("item 7, head", no_runtime, "head, with the order of the calls in run.err", ordered, head, False, shape, late=True)
run("item 7, base", no_runtime, "base", app, base, True, shape, late=True)
for turn in range(5):
    run(f"item 8, head, {turn + 1} of 5", closed_while_it_starts, "item 8, head", ordered, head)
for turn in range(5):
    run(f"item 8, E_ABORT told, {turn + 1} of 5", closed_while_it_starts, "item 8, E_ABORT told", ordered, abort_told, told_as_fault=True)
for after in (0.02, 0.05, 0.1, 0.15, 0.2, 0.3, 0.4, 0.6, 0.8, 1.2):
    run(f"beyond the card, closed {after} s after the window shows, head", closed_while_it_starts, "beyond the card, head", ordered, head, after=after)
run("the known limit, no runtime, head", no_runtime, "head, with the order of the calls in run.err", ordered, head, False, shape, unheard=True)
run("the known limit, no runtime, base", no_runtime, "base", app, base, True, shape, unheard=True)
finish()
