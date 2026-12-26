"""The items that measure the time, compare the head with its base or plant a change, on the app run from the source by pythonw, so with run.log and run.err. The trees are the commits themselves."""

import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from drive import LOGOFF, NATIVE, by_the_x, by_the_x_of_the_page, cancelled, closed_while_it_starts, ended, finish, killed, no_runtime, normal_shape, planted, run, say, timed

HEAD = "90232a5bb7f2d0f5cee6e6bc51d59f494a6307e3"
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
run("1, the time to the disk, head", timed, "1, head", marked, head, 0, 10)
run("1, the time to the disk after 200 records, head", timed, "1, head", marked, head, 200, 20)
run("2, the time to the disk after 200 records, the pause back", timed, "2, the pause back", marked, paused, 200, 20, plant=True)
for turn in range(5):
    run(f"3, head, {turn + 1} of 5", closed_while_it_starts, "3, head", ordered, head)
for turn in range(5):
    run(f"3, E_ABORT told, {turn + 1} of 5", closed_while_it_starts, "3, E_ABORT told", ordered, abort_told, told_as_fault=True)
run("4, head", no_runtime, "head, with the order of the calls in run.err", ordered, head, False, shape, late=True)
run("4, base", no_runtime, "base", app, base, True, shape, late=True)
run("5, the end of the session, head", ended, "head", app, head, False)
run("5, the X of Windows, head", by_the_x, "5, head", app, head)
run("5, the X of the page, head", by_the_x_of_the_page, "head", debugged, head)
for after in (0.02, 0.05, 0.1, 0.15, 0.2, 0.3, 0.4, 0.6, 0.8, 1.2):
    run(f"beyond, closed {after} s after the window shows, head", closed_while_it_starts, "beyond, head", ordered, head, after=after)
run("card 2, head", killed, "head", app, head, False)
run("card 2, the graphics process and native code, head", killed, "head", app, head, False, NATIVE)
run("card 2, base", killed, "base", app, base, True)
run("card 3, signing out, head", ended, "head", app, head, False, LOGOFF)
run("card 3, base", ended, "base", app, base, True)
run("card 4, head", cancelled, "head", app, head)
run("card 6, with the guard", planted, "the plant with the guard", app, guarded, True)
run("card 6, without the guard", planted, "the plant without the guard", app, bare, False)
run("the known limit, no runtime, head", no_runtime, "head, with the order of the calls in run.err", ordered, head, False, shape, unheard=True)
run("the known limit, no runtime, base", no_runtime, "base", app, base, True, shape, unheard=True)
finish()
