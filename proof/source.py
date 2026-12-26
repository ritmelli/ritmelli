"""The items that compare the head with its base, plant an error or measure the time, on the app run from the source by pythonw, so with run.log and run.err. The trees are the commits themselves."""

import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from drive import LOGOFF, NATIVE, by_the_x, cancelled, ended, finish, killed, no_runtime, normal_shape, planted, run, say, timed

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


def with_plant(name: str, *more: tuple[str, str]) -> Path:
    where = tree(name, HEAD)
    file = where / "src" / "ritmelli" / "ports" / "window" / "run.py"
    text = file.read_text("utf-8")
    swaps = (
        ("def _follow(", 'def planted() -> None:\n    raise RuntimeError("planted in started, with a private word")\n\n\ndef _follow('),
        ("        tell(bool(undos))\n", "        tell(bool(undos))\n        planted()\n"),
        *more,
    )
    for old, new in swaps:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    file.write_text(text, "utf-8", newline="\n")
    print(git("diff", cwd=where), flush=True)
    return where


git("fetch", "-q", "--depth=1", "origin", HEAD, BASE)
head, base = tree("head", HEAD), tree("base", BASE)
guarded = with_plant("guarded")
bare = with_plant("bare", ('    @_recorded("window.started")\n', ""))

shape = run("the ordinary run, head", normal_shape, "head", app, head) or {}
run("item 2, head", killed, "head", app, head, False)
run("item 2, the graphics process and native code, head", killed, "head", app, head, False, NATIVE)
run("item 2, base", killed, "base", app, base, True)
run("item 3, head", ended, "head", app, head, False)
run("item 3, signing out, head", ended, "head", app, head, False, LOGOFF)
run("item 3, base", ended, "base", app, base, True)
run("item 4, head", cancelled, "head", app, head)
run("item 5, head", by_the_x, "head", app, head)
run("item 6, with the guard", planted, "the plant with the guard", app, guarded, True)
run("item 6, without the guard", planted, "the plant without the guard", app, bare, False)
run("item 7, head", no_runtime, "head", app, head, False, shape)
run("item 7, base", no_runtime, "base", app, base, True, shape)
run("item 3, the time to the disk", timed, marked, head, 0, 10)
run("item 3, the time to the disk after 200 records", timed, marked, head, 200, 10)
finish()
