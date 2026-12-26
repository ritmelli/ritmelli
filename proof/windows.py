"""Two test builds of the head, 0.900.1 and 0.900.2, and then the script of the item, on a Windows runner as administrator."""

import ctypes
import os
import subprocess
import sys
import tempfile
import textwrap
from ctypes import wintypes
from pathlib import Path

HEAD = "8da15edef735e0b54586ea9458201d1f815db7b9"
ROOT = Path(__file__).resolve().parents[1]
DRIVE = Path(ROOT.anchor)
WORK = Path(tempfile.mkdtemp(prefix="part-", dir=os.environ["RUNNER_TEMP"]))
SHELL = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"]
# pwsh and uv leave these for their own children: Windows PowerShell and build.ps1 want none
LEFT = {"VIRTUAL_ENV", "PSMODULEPATH", "PYTHONPATH"}
ENV = {name: value for name, value in os.environ.items() if name.upper() not in LEFT}
ENV["PYTHONIOENCODING"] = "utf-8"
ADMINISTRATORS, TOKEN_OWNER, ADJUST_DEFAULT_AND_QUERY = "S-1-5-32-544", 4, 0x88


def started(*command: object, **more: object) -> subprocess.Popen[bytes]:
    return subprocess.Popen([str(each) for each in command], cwd=ROOT, env=ENV, **more)


def must(*command: object) -> None:
    if code := started(*command).wait():
        raise SystemExit(f"{command[:3]} exited with {code}")


def inno() -> None:
    """The Inno Setup of the job Build, by the script of its action."""
    action = (ROOT / ".github/actions/inno-setup/action.yml").read_text("utf-8")
    script = WORK / "inno.ps1"
    script.write_text("$ErrorActionPreference = 'Stop'\n" + textwrap.dedent(action.partition("run: |\n")[2]), "ascii")
    must(*SHELL, script)


def freeze() -> None:
    must("git", "fetch", "-q", "--depth=1", "origin", HEAD)
    builds = []
    for name, version in (("h1", "0.900.1"), ("h2", "0.900.2")):
        must("git", "worktree", "add", "-q", "--detach", DRIVE / name, HEAD)
        log, out = (WORK / f"{name}.log").open("w+b"), WORK / f"builds/build-{version}"
        ours = ("-Tree", DRIVE / name, "-Version", version, "-Local", DRIVE / f"{name}l", "-Out", out)
        builds.append((log, started(*SHELL, ROOT / "proof/freeze.ps1", *ours, stdout=log, stderr=log)))
    codes = [build.wait() for _, build in builds]
    for log, _ in builds:
        log.seek(0)
        print(*log.read().decode("ascii", "backslashreplace").splitlines()[-60 if any(codes) else -1 :], sep="\n", flush=True)
    if any(codes):
        raise SystemExit(f"a build failed: {codes}")


def owner_as_in_powershell() -> None:
    """A job that runs its tests in the bash of Git leaves the user as the owner of each file its processes create.
    The setup then refuses the app folder it made. PowerShell and the Explorer leave Administrators as the owner."""
    kernel, security = ctypes.WinDLL("kernel32"), ctypes.WinDLL("advapi32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    token, sid = wintypes.HANDLE(), ctypes.c_void_p()

    def done(worked: int) -> None:
        if not worked:
            raise ctypes.WinError(ctypes.get_last_error())

    here = wintypes.HANDLE(kernel.GetCurrentProcess())
    done(security.OpenProcessToken(here, ADJUST_DEFAULT_AND_QUERY, ctypes.byref(token)))
    done(security.ConvertStringSidToSidW(ADMINISTRATORS, ctypes.byref(sid)))
    done(security.SetTokenInformation(token, TOKEN_OWNER, ctypes.byref(sid), ctypes.sizeof(sid)))


inno()
freeze()
owner_as_in_powershell()
sys.exit(started(*SHELL, ROOT / "proof" / sys.argv[1], "-From", WORK / "builds", "-Work", WORK / "round").wait())
