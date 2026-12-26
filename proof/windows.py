"""One part of the card on a Windows runner: items (1, 3, 5, 6 and the plant), exe (item 2),
update (item 4) or folder (its last line, with the exe of main and then with the one of the head)."""

import os
import subprocess
import sys
import tempfile
import textwrap
import time
from pathlib import Path

HEAD = "dd0abb0cd483c2c7ebcc37c77ac4385648929331"
BASE = "ca1b6c7bb2b81686f7645ac984bc7ef9020b99c9"
ROOT = Path(__file__).resolve().parents[1]
DRIVE = Path(ROOT.anchor)
WORK = Path(tempfile.mkdtemp(prefix="part-", dir=os.environ["RUNNER_TEMP"]))
BASH = r"C:\Program Files\Git\bin\bash.exe"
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
    must("git", "fetch", "-q", "--depth=1", "origin", "+refs/heads/main:refs/remotes/origin/main", BASE)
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


def items() -> int:
    said("== ITEM 1, the command of the card")
    line = r"printf 'x\n' | uv run python -m ritmelli.app --source youtube"
    code = run(BASH, "-c", line)
    said(f"exit {code}")
    return run(sys.executable, "-u", "proof/items.py") or int(code != 70)


def exe() -> int:
    inno()
    trees = freeze(("h1", HEAD, "0.900.1"), ("m1", BASE, "0.900.1"))
    built = [trees[name] / "dist/ritmelli/ritmelli.exe" for name in ("h1", "m1")]
    code = run(sys.executable, "-u", "proof/exe.py", *built)
    said(f"exe.py exited with {code}")
    return code


def update() -> int:
    inno()
    freeze(("h1", HEAD, "0.900.1"), ("h2", HEAD, "0.900.2"))
    code = run(*SHELL, "proof/update.ps1", "-From", WORK / "h", "-Work", WORK / "round", "-Head", HEAD)
    said(f"update.ps1 exited with {code}")
    return code


def folder() -> int:
    inno()
    freeze(("h1", HEAD, "0.900.1"), ("m1", BASE, "0.900.1"))
    head = WORK / "h" / "build-0.900.1"
    code = run(*SHELL, "proof/update.ps1", "-From", WORK / "m", "-Work", WORK / "round", "-Head", BASE, "-Main", "-Then", head, "-ThenHead", HEAD)
    said(f"update.ps1 -Main -Then exited with {code}")
    return code


part = (ROOT / "proof/part.txt").read_text("ascii").strip()
said(f"== part {part}, {sys.platform}, {os.environ.get('ImageOS')} {os.environ.get('ImageVersion')}")
proved_tree()
sys.exit({"items": items, "exe": exe, "update": update, "folder": folder}[part]())
