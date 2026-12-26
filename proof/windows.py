"""Item 6 of the card, on a Windows runner as administrator: the update between two test builds of the head."""

import ctypes
import os
import subprocess
import sys
import tempfile
import textwrap
import time
from ctypes import wintypes
from pathlib import Path

HEAD = "ed0b87e4c2107b742491316c749564c1ec236f80"
ROOT = Path(__file__).resolve().parents[1]
DRIVE = Path(ROOT.anchor)
WORK = Path(tempfile.mkdtemp(prefix="part-", dir=os.environ["RUNNER_TEMP"]))
SHELL = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"]
# pwsh and uv leave these for their own children: Windows PowerShell and build.ps1 want none
LEFT = {"VIRTUAL_ENV", "PSMODULEPATH", "PYTHONPATH", "PYTEST_CURRENT_TEST", "PYTEST_VERSION"}
ENV = {name: value for name, value in os.environ.items() if name.upper() not in LEFT}
ENV["PYTHONIOENCODING"] = "utf-8"
ADMINISTRATORS = "S-1-5-32-544"
TOKEN_OWNER = 4
ADJUST_DEFAULT_AND_QUERY = 0x88


def said(what: str) -> None:
    print(what, flush=True)


def run(*command: object, **more: object) -> int:
    return subprocess.run([str(each) for each in command], cwd=ROOT, env=ENV, check=False, **more).returncode


def must(*command: object) -> None:
    if code := run(*command):
        raise SystemExit(f"{command[0]} {command[1:3]} exited with {code}")


def proved_tree() -> None:
    must("git", "--no-pager", "diff", "--stat", HEAD, "HEAD")
    others = [f":!installer/e2e/{name}.ps1" for name in ("aftermath_proof", "clean_machine", "filter_dll", "machine_setup")]
    own = [":!proof", ":!src/ritmelli/diagnostics/aaa_proof_test.py", *others]
    must("git", "diff", "--quiet", HEAD, "HEAD", "--", ".", *own)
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


def owner_as_in_powershell() -> None:
    """A job that runs its tests in the bash of Git leaves the user as the owner of each file its processes create.
    The setup then refuses the app folder it made. PowerShell and the Explorer leave Administrators as the owner."""
    kernel, security = ctypes.WinDLL("kernel32"), ctypes.WinDLL("advapi32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    token, sid = wintypes.HANDLE(), ctypes.c_void_p()

    def done(worked: int) -> None:
        if not worked:
            raise ctypes.WinError(ctypes.get_last_error())

    def owner() -> str:
        room, size, text = ctypes.create_string_buffer(256), wintypes.DWORD(), wintypes.LPWSTR()
        done(security.GetTokenInformation(token, TOKEN_OWNER, room, len(room), ctypes.byref(size)))
        held = ctypes.c_void_p.from_buffer(room)
        done(security.ConvertSidToStringSidW(held, ctypes.byref(text)))
        return "Administrators" if text.value == ADMINISTRATORS else "the user"

    here = wintypes.HANDLE(kernel.GetCurrentProcess())
    done(security.OpenProcessToken(here, ADJUST_DEFAULT_AND_QUERY, ctypes.byref(token)))
    before = owner()
    done(security.ConvertStringSidToSidW(ADMINISTRATORS, ctypes.byref(sid)))
    done(security.SetTokenInformation(token, TOKEN_OWNER, ctypes.byref(sid), ctypes.sizeof(sid)))
    said(f"the owner of a new file: {before}, now {owner()}")


FOLDER = """
from ritmelli.machine.installed import UPDATE_FOLDER
print("UPDATE_FOLDER of the head is", UPDATE_FOLDER)
"""

said(f"== {sys.platform}, {os.environ.get('ImageOS')} {os.environ.get('ImageVersion')}, Python {sys.version.split()[0]}")
proved_tree()
must(sys.executable, "-c", FOLDER)
must("git", "--no-pager", "grep", "-n", "UPDATE_FOLDER", HEAD, "--", "src/ritmelli/app.py")
inno()
freeze(("h1", "0.900.1"), ("h2", "0.900.2"))
owner_as_in_powershell()
updated = run(*SHELL, "proof/update.ps1", "-From", WORK / "builds", "-Work", WORK / "round", "-Head", HEAD)
said(f"update.ps1 exited with {updated}")
sys.exit(updated)
