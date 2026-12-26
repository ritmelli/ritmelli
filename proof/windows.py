"""Item 4, on a Windows runner as administrator: two test builds of the head as it is, and the update from one to the other."""
import ctypes, os, subprocess, sys, tempfile, textwrap
from ctypes import wintypes
from pathlib import Path

HEAD = "3c0f9509eb6b349c78cf60f99befc6dbbde911cc"
ROOT = Path(__file__).resolve().parents[1]
WORK = Path(tempfile.mkdtemp(prefix="part-", dir=os.environ["RUNNER_TEMP"]))
SHELL = ("powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File")
# what uv, pytest and pwsh leave for their own children, and build.ps1 does not want
LEFT = {"VIRTUAL_ENV", "PSMODULEPATH", "PYTHONPATH", "PYTEST_CURRENT_TEST", "PYTEST_VERSION"}
ENV = {name: value for name, value in os.environ.items() if name.upper() not in LEFT} | {"PYTHONIOENCODING": "utf-8"}
IMPORTS = "import sys, ritmelli.update.client; print('the round imports ritmelli.diagnostics.stall:', 'ritmelli.diagnostics.stall' in sys.modules)"


def started(*command, **more):
    return subprocess.Popen([str(each) for each in command], cwd=ROOT, env=ENV, **more)


def must(*command):
    if code := started(*command).wait():
        raise SystemExit(f"{command[:6]} exited with {code}")


def two_builds():
    builds = []
    for version in ("0.900.1", "0.900.2"):
        tree, log = Path(ROOT.anchor) / f"h{version[-1]}", WORK / f"{version}.log"
        must("git", "worktree", "add", "-q", "--detach", tree, HEAD)
        freeze = (*SHELL, "proof/freeze.ps1", "-Tree", tree, "-Version", version, "-Local", f"{tree}l", "-Out", WORK / f"build-{version}")
        builds.append((version, log, started(*freeze, stdout=log.open("wb"), stderr=subprocess.STDOUT)))
    codes = [build.wait() for _, _, build in builds]
    for (version, log, _), code in zip(builds, codes):
        print(f"build {version}: exit {code}", *log.read_text("utf-8", "replace").splitlines()[-60:] if code else (), sep="\n", flush=True)
    if any(codes):
        raise SystemExit("a build failed")


def administrators_own_new_files():
    """The bash of the job makes the user the owner of each new file, and the setup refuses such an app folder.
    PowerShell and the Explorer leave Administrators as the owner."""
    kernel, security = ctypes.WinDLL("kernel32"), ctypes.WinDLL("advapi32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    token, sid, owner, query = wintypes.HANDLE(), ctypes.c_void_p(), 4, 0x88
    for done in (
        lambda: security.OpenProcessToken(wintypes.HANDLE(kernel.GetCurrentProcess()), query, ctypes.byref(token)),
        lambda: security.ConvertStringSidToSidW("S-1-5-32-544", ctypes.byref(sid)),
        lambda: security.SetTokenInformation(token, owner, ctypes.byref(sid), ctypes.sizeof(sid)),
    ):
        if not done():
            raise ctypes.WinError(ctypes.get_last_error())


must(sys.executable, "-c", IMPORTS)
inno = WORK / "inno.ps1"
steps = (ROOT / ".github/actions/inno-setup/action.yml").read_text("utf-8").partition("run: |\n")[2]
inno.write_text("$ErrorActionPreference = 'Stop'\n" + textwrap.dedent(steps), "ascii")
must(*SHELL, inno)
two_builds()
administrators_own_new_files()
must(*SHELL, "proof/update.ps1", "-Work", WORK, "-Head", HEAD)
