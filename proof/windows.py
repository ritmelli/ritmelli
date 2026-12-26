"""Items 2 and 3 of the card, on a Windows runner as administrator: the crashes of the children, then the
update between two test builds of the head."""

import os
import subprocess
import sys
import tempfile
import textwrap
import time
from pathlib import Path

HEAD = "a79108d6e57989f058c1c77cc938d1b746a8d822"
ROOT = Path(__file__).resolve().parents[1]
DRIVE = Path(ROOT.anchor)
WORK = Path(tempfile.mkdtemp(prefix="part-", dir=os.environ["RUNNER_TEMP"]))
SHELL = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"]
# pwsh and uv leave these for their own children: Windows PowerShell and build.ps1 want none
LEFT = {"VIRTUAL_ENV", "PSMODULEPATH", "PYTHONPATH", "PYTEST_CURRENT_TEST", "PYTEST_VERSION"}
ENV = {name: value for name, value in os.environ.items() if name.upper() not in LEFT}
ENV["PYTHONIOENCODING"] = "utf-8"
IN_A_SECOND_THREAD = ("0xC0000006", "0xC000008E", "0xC0000091", "0xC0000095")
results: dict[str, str] = {}


def said(what: str) -> None:
    print(what, flush=True)


def run(*command: object, **more: object) -> int:
    return subprocess.run([str(each) for each in command], cwd=ROOT, env=ENV, check=False, **more).returncode


def must(*command: object) -> None:
    if code := run(*command):
        raise SystemExit(f"{command[0]} {command[1:3]} exited with {code}")


def case(*words: object) -> None:
    """Each case is a new process: the same crash within a minute leaves only the record of its end."""
    name = " ".join(str(each) for each in words if not isinstance(each, Path))
    said(f"== case {name}")
    try:
        code = run(sys.executable, "-u", "proof/native.py", *words, timeout=120)
    except subprocess.TimeoutExpired:
        code = "past 120 s"
    results[name] = "OK" if code == 0 else f"FAILED ({code})"
    said(f"case {name}: {results[name]}")


def proved_tree() -> None:
    must("git", "--no-pager", "diff", "--stat", HEAD, "HEAD")
    must("git", "diff", "--quiet", HEAD, "HEAD", "--", ".", ":!proof", ":!src/ritmelli/machine/aaa_proof_test.py")
    said(f"this tree is {HEAD[:7]} plus the files of the proof")


def inno() -> None:
    action = (ROOT / ".github/actions/inno-setup/action.yml").read_text("utf-8")
    script = WORK / "inno.ps1"
    script.write_text("$ErrorActionPreference = 'Stop'\n" + textwrap.dedent(action.partition("run: |\n")[2]), "ascii")
    must(*SHELL, script)


def freeze(*wanted: tuple[str, str]) -> None:
    """Each one is a folder and a version. They are built at the same time."""
    began, builds = time.monotonic(), []
    for name, version in wanted:
        must("git", "worktree", "add", "-q", "--detach", DRIVE / name, HEAD)
        log = (WORK / f"{name}.log").open("wb")
        out = WORK / "builds" / f"build-{version}"
        command = [*SHELL, ROOT / "proof/freeze.ps1", "-Tree", DRIVE / name, "-Version", version, "-Local", DRIVE / f"{name}l", "-Out", out]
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


IMPORTS = """
import sys
import ritmelli.machine.processes, ritmelli.update.client
for name in ("child", "dump"):
    print("the update round imports", sys.modules[f"ritmelli.ports.process.{name}"].__name__)
"""

said(f"== {sys.platform}, {os.environ.get('ImageOS')} {os.environ.get('ImageVersion')}, Python {sys.version.split()[0]}")
proved_tree()
for code in IN_A_SECOND_THREAD:
    case("second_thread", code)
for code in IN_A_SECOND_THREAD[1:3]:
    case("float_in_main", code)
case("abort")
case("caught")
must(sys.executable, "-c", IMPORTS)
inno()
freeze(("h1", "0.900.1"), ("h2", "0.900.2"))
exe = DRIVE / "h1/dist/ritmelli/ritmelli.exe"
case("exe", exe)
case("exe_outside", exe)
updated = run(*SHELL, "proof/update.ps1", "-From", WORK / "builds", "-Work", WORK / "round", "-Head", HEAD)
results["update"] = "OK" if updated == 0 else f"FAILED ({updated})"
said("== results")
for name, result in results.items():
    said(f"{name}: {result}")
sys.exit(set(results.values()) != {"OK"})
