"""The head and its base from the source, by pythonw, so with run.log and run.err. The trees are the commits themselves."""

import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from drive import closed_while_it_starts, finish, no_runtime, normal_shape, run, say
from measure import clean, debugged, late, paired, titles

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
shape = run("the ordinary run, head", normal_shape, "head", *head) or {}
run("item 1, head", no_runtime, "head", *head, False, shape)
run("item 1, base", no_runtime, "base", *base, True, shape, unheard=True)
plant = ordered, tree("plant", HEAD)
port, call = plant[1] / "src/ritmelli/ports/window/run.py", b"        webview2.EnsureCoreWebView2Async(None)\n"
text = port.read_bytes().replace(b"\r\n", b"\n")
assert text.count(call) == 1
port.write_bytes(text.replace(call, b""))
say("the plant:", git("diff", "--ignore-space-at-eol", cwd=plant[1]))
run("item 5, the second call taken out: item 1 gives no title bar and no fault", no_runtime, "plant", *plant, True, shape, unheard=True)
with debugged():
    paired(head, base, 20)
for turn in range(5):
    run(f"item 4, head, {turn + 1} of 5", closed_while_it_starts, "item 4, head", *head)
took = []
for turn, order in enumerate([("base", "head")] * 3 + [("head", "base")] * 3):
    for name in order:
        given = head if name == "head" else base
        took.append((name, run(f"item 3, {name}, pair {turn + 1}, {' then '.join(order)}", late, f"{name}, pair {turn + 1}", *given)))
clean()
for name in ("head", "base"):
    given = head if name == "head" else base
    took.append((f"{name} after the ones left were ended", run(f"item 3, {name}, after the ones left were ended", late, f"{name}, after the ones left were ended", *given)))
    clean()
say("SUMMARY item 3, in the order they ran:", [(name, each and round(each, 1)) for name, each in took])
titles(shape)
finish()
