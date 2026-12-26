"""The head and its base from the source, by pythonw, so with run.log and run.err. The trees are the commits themselves."""

import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from drive import finish, kept_maximized, run, say

HEAD = "e0d8d35d6100795a07487f41c381e84847123a58"
BASE = "33631db2426f15b3824f7bd9de3e28e1c49fc912"
pythonw = str(Path(sys.executable).with_name("pythonw.exe"))
ordered = [pythonw, str(Path(__file__).with_name("ordered.py").resolve())]


def git(*what: str, cwd: Path | None = None) -> str:
    return subprocess.run(["git", *what], cwd=cwd, check=True, capture_output=True, encoding="utf-8").stdout.strip()


def tree(name: str, commit: str) -> Path:
    where = Path(os.environ["RUNNER_TEMP"]) / f"tree-{name}"
    git("worktree", "add", "--detach", str(where), commit)
    say(name, git("rev-parse", "HEAD", cwd=where), "changed:", git("status", "--short", cwd=where) or "nothing")
    return where


git("fetch", "-q", "--depth=1", "origin", HEAD, BASE)
head, base = (ordered, tree("head", HEAD)), (ordered, tree("base", BASE))
plant = ordered, tree("plant", HEAD)
port, call = plant[1] / "src/ritmelli/ports/window/run.py", b"        webview2.EnsureCoreWebView2Async(None)\n"
text = port.read_bytes().replace(b"\r\n", b"\n")
assert text.count(call) == 1
port.write_bytes(text.replace(call, b""))
say("the plant:", git("diff", "--ignore-space-at-eol", cwd=plant[1]))
earlier = ordered, tree("earlier", HEAD)
port = earlier[1] / "src/ritmelli/ports/window/run.py"
text, restore = port.read_bytes().replace(b"\r\n", b"\n"), b"        _restore(window, bounds, asked)\n"
assert text.count(restore + call) == 1
port.write_bytes(text.replace(restore + call, call + restore))
say("the second call one line earlier:", git("diff", "--ignore-space-at-eol", cwd=earlier[1]))
for saved in (False, True):
    for name, given in (("base", base), ("head", head), ("one line earlier", earlier), ("base again", base), ("head again", head), ("one line earlier again", earlier)):
        run(f"{name}, {saved}", kept_maximized, name, *given, saved)
finish()
