"""Throwaway measure of an app that closes while a page connects, on this change and on main."""

import collections
import os
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
here = Path.cwd()
base = Path(os.environ["RUNNER_TEMP"]) / "base"
subprocess.run(["git", "worktree", "add", "-q", "--detach", str(base), "HEAD^1"], check=True)
print(subprocess.run(["git", "log", "-1", "--format=%H %s", "HEAD^1"], capture_output=True, encoding="utf-8").stdout, flush=True)


def ran(tree: Path, *what: str) -> None:
    print("====", tree.name, *what, flush=True)
    done = subprocess.run([sys.executable, *what], env=os.environ | {"PYTHONPATH": str(tree / "src")}, capture_output=True, encoding="utf-8", errors="replace")
    print(done.stdout[-60000:], done.stderr[-3000:] if done.returncode else "", f"exit {done.returncode}", flush=True)


ran(here, "proof/closes.py", "40", "0", str(here), str(base))
ran(here, "proof/closes.py", "15", "4", str(here), str(base))
raise SystemExit(0)
