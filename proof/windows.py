"""The part of the card that needs a Windows runner as administrator: the update between two test builds."""

import os
import subprocess
import sys
import tempfile
import textwrap
import time
from pathlib import Path

HEAD = "47182aa3ac558959a4f925435903d6040fea3045"
ROOT = Path(__file__).resolve().parents[1]
DRIVE = Path(ROOT.anchor)
WORK = Path(tempfile.mkdtemp(prefix="part-", dir=os.environ["RUNNER_TEMP"]))
SHELL = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"]
# pwsh and uv leave these for their own children: Windows PowerShell and build.ps1 want none
LEFT = {"VIRTUAL_ENV", "PSMODULEPATH", "PYTHONPATH", "PYTEST_CURRENT_TEST", "PYTEST_VERSION"}
ENV = {name: value for name, value in os.environ.items() if name.upper() not in LEFT}
ENV["PYTHONIOENCODING"] = "utf-8"


def said(what: str) -> None:
    print(what, flush=True)


def run(*command: object, **more: object) -> int:
    return subprocess.run([str(each) for each in command], cwd=ROOT, env=ENV, check=False, **more).returncode


def must(*command: object) -> None:
    if code := run(*command):
        raise SystemExit(f"{command[0]} {command[1:3]} exited with {code}")


def proved_tree() -> None:
    must("git", "--no-pager", "diff", "--stat", HEAD, "HEAD")
    must("git", "diff", "--quiet", HEAD, "HEAD", "--", "installer", "filter", "ui", "src", ":!src/ritmelli/machine/aaa_proof_test.py")
    said(f"this tree is {HEAD[:7]} plus the files of the proof")


def inno() -> None:
    action = (ROOT / ".github/actions/inno-setup/action.yml").read_text("utf-8")
    script = WORK / "inno.ps1"
    script.write_text("$ErrorActionPreference = 'Stop'\n" + textwrap.dedent(action.partition("run: |\n")[2]), "ascii")
    must(*SHELL, script)


def freeze(*wanted: tuple[str, str, str]) -> dict[str, Path]:
    """Each one is a name, a commit and a version. They are built at the same time."""
    began, builds, trees = time.monotonic(), [], {}
    for name, commit, version in wanted:
        trees[name] = DRIVE / name
        must("git", "worktree", "add", "-q", "--detach", trees[name], commit)
        log = (WORK / f"{name}.log").open("wb")
        out = WORK / name[0] / f"build-{version}"
        command = [*SHELL, ROOT / "proof/freeze.ps1", "-Tree", trees[name], "-Version", version, "-Local", DRIVE / f"{name}l", "-Out", out]
        builds.append((name, log, subprocess.Popen([str(each) for each in command], cwd=ROOT, env=ENV, stdout=log, stderr=log)))
    codes = {}
    for name, log, build in builds:
        codes[name] = build.wait()
        log.close()
        lines = Path(log.name).read_text("utf-8", "replace").splitlines()
        said(f"-- build {name}: exit {codes[name]}, {time.monotonic() - began:.0f} s")
        for line in lines[-60 if codes[name] else -1:]:
            said(f"   | {line[:300]}")
    if any(codes.values()):
        raise SystemExit("a build failed")
    return trees


IMPORTS = """
import sys
import ritmelli.machine.processes, ritmelli.update.client
print("the update round imports", sys.modules["ritmelli.ports.process.child"].__file__)
"""


def update() -> int:
    must(sys.executable, "-c", IMPORTS)
    try:
        raced = run(sys.executable, "-u", "proof/windows_race.py", timeout=60)
        said(f"windows_race.py exited with {raced}")
    except subprocess.TimeoutExpired:
        said("windows_race.py ran past 60 s: no answer from it")
    inno()
    freeze(("h1", HEAD, "0.900.1"), ("h2", HEAD, "0.900.2"))
    code = run(*SHELL, "proof/update.ps1", "-From", WORK / "h", "-Work", WORK / "round", "-Head", HEAD)
    said(f"update.ps1 exited with {code}")
    return code


said(f"== {sys.platform}, {os.environ.get('ImageOS')} {os.environ.get('ImageVersion')}")
proved_tree()
sys.exit(update())
