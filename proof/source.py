"""The items that compare the head with its base, plant an error or measure the time, on the app run from the source by pythonw, so with run.log and run.err. The trees are the commits themselves."""

import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from drive import by_the_x_of_the_page, finish, no_runtime, normal_shape, run, say, timed

HEAD = "fde622812812cfd1eef0124fedb1bd8d4018555f"
BASE = "dd3ca3258587145dd6ae39af36f940e6dc1f66f9"
pythonw = str(Path(sys.executable).with_name("pythonw.exe"))
app = [pythonw, "-m", "ritmelli.app"]
marked = [pythonw, str(Path(__file__).with_name("marked.py").resolve())]


def git(*what: str, cwd: Path | None = None) -> str:
    return subprocess.run(["git", *what], cwd=cwd, check=True, capture_output=True, encoding="utf-8").stdout.strip()


def tree(name: str, commit: str) -> Path:
    where = Path(os.environ["RUNNER_TEMP"]) / f"tree-{name}"
    git("worktree", "add", "--detach", str(where), commit)
    say(name, git("rev-parse", "HEAD", cwd=where))
    return where


git("fetch", "-q", "--depth=1", "origin", HEAD, BASE)
head, base = tree("head", HEAD), tree("base", BASE)
debugged = [pythonw, str(Path(__file__).with_name("debugged.py").resolve())]
ordered = [pythonw, str(Path(__file__).with_name("ordered.py").resolve())]

shape = run("the ordinary run, head", normal_shape, "head", app, head) or {}
run("item 3, the time to the disk after 200 records, again", timed, marked, head, 200, 10)
run("item 5, the X of the page, head", by_the_x_of_the_page, "head", debugged, head)
run("item 7, head, the order of the calls", no_runtime, "head, with the order of the calls in run.err", ordered, head, False, shape)
run("item 7, head, a failure that comes later", no_runtime, "head, with the order of the calls in run.err", ordered, head, False, shape, late=True)
run("item 7, base, a failure that comes later", no_runtime, "base", app, base, True, shape, late=True)
finish()
