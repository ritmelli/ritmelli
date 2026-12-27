"""Throwaway proof of an app that closes while a page connects, on a Windows runner, on this change and on its base."""

import os
import subprocess
import sys
from pathlib import Path

HEAD, BASE = "e1dd49b78b4a8f050a125f8e5757283dd94d5427", "63c2f348241deec0ce43e1784e322c98abc11b8f"
RUN = "src/ritmelli/transports/run.py"
TESTS = ("-m", "pytest", "-q", "-p", "no:cacheprovider", "src/ritmelli/transports/late_page_test.py")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
here, base = Path.cwd(), Path(os.environ["RUNNER_TEMP"]) / "base"
crashed: list[str] = []


def git(*what: str) -> str:
    return subprocess.run(["git", *what], check=True, capture_output=True, encoding="utf-8").stdout.strip()


def ran(name: str, *what: str, code: int = 0) -> None:
    print(f"==== {name}: python {' '.join(what)}", flush=True)
    env = os.environ | {"PYTHONPATH": str(here / "src")}
    done = subprocess.run([sys.executable, *what], env=env, capture_output=True, encoding="utf-8", errors="replace")
    print(done.stdout[-20000:], done.stderr[-3000:] if done.returncode else "", f"exit {done.returncode}", flush=True)
    if done.returncode != code:
        crashed.append(f"{name}: python {' '.join(what)} gave {done.returncode}, not {code}")


print("the head proved:", git("rev-parse", "HEAD^1"), "the src of this tree is the one of that head:", not git("diff", "--name-only", HEAD, "HEAD", "--", "src", "ui", "catalog"))
git("fetch", "-q", "--depth=1", "origin", BASE)
git("worktree", "add", "-q", "--detach", str(base), BASE)
print("the base:", git("-C", str(base), "rev-parse", "HEAD"), flush=True)
for _ in range(5):
    ran("head", *TESTS)
ran("head", "proof/race.py", "200")
ran("head", "proof/race.py", "20", "logged")
ran("head", "proof/race.py", "20", "raised")
git("checkout", "-q", BASE, "--", RUN)
print("changed in the tree:", git("diff", "--name-only", "HEAD"), flush=True)
ran("run.py of the base", *TESTS, code=1)
ran("run.py of the base", "proof/race.py", "200")
ran("run.py of the base", "proof/race.py", "20", "logged")
ran("run.py of the base", "proof/race.py", "20", "raised")
git("checkout", "-q", "HEAD", "--", RUN)
print("changed in the tree:", git("diff", "--name-only", "HEAD") or "nothing", flush=True)
ran("both", "proof/closes.py", "40", "0", ".", str(base))
ran("both", "proof/closes.py", "15", "4", ".", str(base))
print("==== unexpected:", crashed or "nothing", flush=True)
raise SystemExit(bool(crashed))
