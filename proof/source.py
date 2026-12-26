"""The items that measure the time, compare the head with its base or plant a change, on the app run from the source by pythonw, so with run.log and run.err. The trees are the commits themselves."""

import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from drive import LOGOFF, by_the_x, by_the_x_of_the_page, cancelled, ended, finish, planted, run, say, slower, timed

HEAD = "e3fbec3b6872bf001b8184bcd9154703469957a1"
BASE = "9a538f9799049ac2345245d90512cee40926f713"
WINDOW, JOURNAL = "src/ritmelli/ports/window/run.py", "src/ritmelli/diagnostics/journal.py"
GUARD = '@_recorded("window.closed")\n'
WHY = '    if str(closed.CloseReason) == "WindowsShutDown":\n'
RAISES = 'def planted() -> None:\n    raise RuntimeError("planted in closed, with a private word")\n\n\n'
pythonw = str(Path(sys.executable).with_name("pythonw.exe"))
app = [pythonw, "-m", "ritmelli.app"]
marked, debugged = ([pythonw, str(Path(__file__).with_name(name).resolve())] for name in ("marked.py", "debugged.py"))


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
guarded = with_plant("guarded", WINDOW, (GUARD, RAISES + GUARD), (WHY, "    planted()\n" + WHY))
bare = with_plant("bare", WINDOW, (GUARD, RAISES), (WHY, "    planted()\n" + WHY))

run("item 3, head", ended, "head", app, head, False)
run("item 3, signing out, head", ended, "head", app, head, False, LOGOFF)
run("item 3, base", ended, "base", app, base, True)
run("item 3, the time to the disk, 10 closes, head", timed, "item 3, head", marked, head, 0, 10)
plain = run("item 3, the time to the disk after 200 records, 20 closes, head", timed, "item 3, head", marked, head, 200, 20)
late = run("item 3, the pause back, 20 closes after 200 records", timed, "item 3, the pause back", marked, paused, 200, 20, plant=True)
run("item 3, the pause back is slower", slower, plain, late)
run("item 4, head", cancelled, "head", app, head)
run("item 4, base", cancelled, "base", app, base)
run("item 5, the X of Windows, head", by_the_x, "head", app, head)
run("item 5, the X of the page, head", by_the_x_of_the_page, "head", debugged, head)
run("item 5, the X of Windows, base", by_the_x, "base", app, base)
run("item 6, closed by the end of the session", planted, "the plant", app, guarded, True)
run("item 6, closed by the X", planted, "the plant", app, guarded, False)
run("beyond the card, the plant of item 6 without the guard", planted, "the plant without the guard", app, bare, True, guarded=False)
finish()
