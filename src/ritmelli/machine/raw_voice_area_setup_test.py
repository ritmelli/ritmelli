"""installer/e2e/raw_voice_area.ps1 with the published setup of Ritmelli, on a runner of
GitHub Actions, which is thrown away: whatever way a run ends, the PC is as it was. The
photo that says so is made here, from the outside, with no function of the script. NOW,
in raw_voice_area_script_test.py, says which cases a push runs."""

import base64
import ctypes
import difflib
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zlib
from collections import Counter
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from ritmelli.machine.installed import APO_KEY, OUR_CLSIDS
from ritmelli.machine.protected_folder import ADMINISTRATORS
from ritmelli.machine.raw_voice_area_script_test import (
    NOW,
    ROOT,
    SCRIPT,
    SHELL,
    WINDOW,
    finish,
    lacks,
    new_id,
    read,
    start,
)

if sys.platform == "win32":
    import winreg

pytestmark = pytest.mark.skipif(
    sys.platform != "win32"
    or os.environ.get("GITHUB_ACTIONS") != "true"
    or os.environ.get("GITHUB_JOB") != "pytest",
    reason="the Windows pytest job of GitHub Actions",
)

URL = (
    "https://github.com/ritmelli/ritmelli-releases/releases/download/v1.1.0/"
    "Ritmelli-1.1.0-setup.exe"
)
SIZE = 178_234_845
SHA256 = "7a89385aee69e075fdccee5a384449125015d25e698e5348330b8d6a28052d40"
SCRIPT_BLOB = "c88dd77ebcce3b0f416a2a65bc58a832e67585de"
PIECES = Path(__file__).with_suffix(".ps1")
SILENT = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]
MARK = "[ZoneTransfer]\r\nZoneId=3\r\n"
WINDOWS_2025 = 26100

CURRENT = r"SOFTWARE\Microsoft\Windows\CurrentVersion"
UNINSTALL = rf"{CURRENT}\Uninstall"
IS1 = rf"{UNINSTALL}\{{320EB2BD-48BC-420D-8F52-C22F644E47D4}}_is1"
HOOK = r"SOFTWARE\Ritmelli\Atualizador"
MIC = r"SOFTWARE\Ritmelli\Microfone"
SESSION = r"SYSTEM\CurrentControlSet\Control\Session Manager"
RULES = (
    r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy"
    r"\FirewallRules"
)
TREES = (
    ("HKLM", r"SOFTWARE\Ritmelli"),
    ("HKCU", r"SOFTWARE\Ritmelli"),
    ("HKLM", IS1),
    *(("HKLM", rf"SOFTWARE\Classes\CLSID\{clsid}") for clsid in OUR_CLSIDS),
    *(("HKLM", rf"{APO_KEY}\{clsid}") for clsid in OUR_CLSIDS),
    ("HKLM", rf"{CURRENT}\MMDevices\Audio"),
    ("HKLM", rf"{CURRENT}\Run"),
    ("HKCU", rf"{CURRENT}\Run"),
    ("HKLM", r"SOFTWARE\Classes\ritmelli"),
    ("HKCU", r"SOFTWARE\Classes\ritmelli"),
)
CHILDREN = (
    ("HKLM", "SOFTWARE"),
    ("HKCU", "SOFTWARE"),
    ("HKLM", UNINSTALL),
    ("HKLM", APO_KEY.rpartition("\\")[0]),
    ("HKLM", APO_KEY),
)

ACCEPTED: dict[str, str] = {
    "app|unins000.dat": (
        "Inno Setup adds the log of each install to the data of its uninstaller"
    ),
    "firewall|Ritmelli|the id of rule 1": (
        "[Run] of ritmelli.iss deletes the rule Ritmelli and adds it again, and Windows"
        " gives the new one another id; the rule itself is compared apart"
    ),
    rf"reg|HKLM\{IS1}|EstimatedSize": (
        "Inno Setup writes the size of what this install had to copy, and [Files] of"
        " ritmelli.iss copies a voice only when it is missing, as in the first install"
    ),
}

SERVICES = (
    "BITS NgcSvc NgcCtnrSvc NetSetupSvc DoSvc wlidsvc ClipSVC WaaSMedicSvc sppsvc"
    " RemoteRegistry TrustedInstaller PushToInstall dcsvc"
).split()
BY_ITSELF = "it changed on a runner with no run of the script nor of a setup"
WINDOWS: dict[str, str] = {
    **{f"service|{name}|state": BY_ITSELF for name in SERVICES},
    "service|BITS|start": BY_ITSELF,
    rf"reg|HKCU\{CURRENT}\Run|": f"the empty key, with no value: {BY_ITSELF}",
    r"key|HKCU\SOFTWARE|Mozilla": f"default-browser-agent.exe of Firefox: {BY_ITSELF}",
}

Photo = dict[str, str]
Difference = tuple[str, str | None, str | None]


def refusals() -> list[str]:
    """Why nothing may be installed here."""
    wanted = {"GITHUB_ACTIONS": "true", "RUNNER_ENVIRONMENT": "github-hosted"}
    bad = [
        f"{name} is not {want}"
        for name, want in wanted.items()
        if os.environ.get(name) != want
    ]
    if sys.platform == "win32":
        if (build := sys.getwindowsversion().build) != WINDOWS_2025:
            bad.append(f"the build of Windows is {build}, not {WINDOWS_2025}")
        for path in (r"SOFTWARE\Ritmelli", IS1):
            if walk({}, "HKLM", path):
                bad.append(rf"HKLM\{path} is there")
    for folder in ("ProgramFiles", "ProgramFiles(x86)"):
        for name in ("Ritmelli*", "RawVoiceArea*"):
            bad += [f"{p} is there" for p in Path(os.environ[folder]).glob(name)]
    return bad


def own_by_administrators() -> None:
    """The bash of the job makes the user the owner of each new file. The PowerShell
    that a person opens as administrator gives them to Administrators, and the app
    refuses a folder of another owner."""
    windows: Any = ctypes
    kernel = windows.WinDLL("kernel32", use_last_error=True)
    rights = windows.WinDLL("advapi32", use_last_error=True)
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    process = ctypes.c_void_p(kernel.GetCurrentProcess())
    token, administrators = ctypes.c_void_p(), ctypes.c_void_p()
    query_and_adjust_default, token_owner = 0x0088, 4
    done = rights.OpenProcessToken(
        process, query_and_adjust_default, ctypes.byref(token)
    )
    done = done and rights.ConvertStringSidToSidW(
        ctypes.c_wchar_p(ADMINISTRATORS), ctypes.byref(administrators)
    )
    size = ctypes.sizeof(administrators)
    done = done and rights.SetTokenInformation(
        token, token_owner, ctypes.byref(administrators), size
    )
    assert done, windows.WinError(windows.get_last_error())


def ask(part: str, work: Path, *more: str, seconds: float = 60) -> str:
    log = work / f"{part}-{new_id()}.txt"
    code, said = finish(start(asked(part, work, *more), log), log, seconds)
    assert code == 0, f"{part}: exit {code}: {said}"
    return said.strip()


def asked(part: str, work: Path, *more: str) -> list[str]:
    return [*as_a_file(PIECES), "-Part", part, "-Work", str(work), *more]


def as_a_file(script: Path) -> list[str]:
    return [SHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)]


def walk(seen: Photo, hive: str, path: str) -> bool:
    """A registry key and all under it: each value with its kind and its data."""
    if sys.platform != "win32":
        return False
    roots = {"HKLM": winreg.HKEY_LOCAL_MACHINE, "HKCU": winreg.HKEY_CURRENT_USER}
    name = rf"reg|{hive}\{path}|"
    try:
        key = winreg.OpenKey(roots[hive], path)
    except FileNotFoundError:
        return False
    except PermissionError:
        seen[name] = "a key that may not be read"
        return True
    with key:
        seen[name] = "a key"
        keys, values, _ = winreg.QueryInfoKey(key)
        for index in range(values):
            each, data, kind = winreg.EnumValue(key, index)
            shown = data.hex() if isinstance(data, bytes) else json.dumps(data)
            seen[name + each] = f"kind {kind}: {shown}"
        children = [winreg.EnumKey(key, index) for index in range(keys)]
    for child in children:
        walk(seen, hive, rf"{path}\{child}")
    return True


def registry() -> Photo:
    seen: Photo = {}
    if sys.platform != "win32":
        return seen
    for hive, path in TREES:
        if not walk(seen, hive, path):
            seen[rf"reg|{hive}\{path}|"] = "no key"
    roots = {"HKLM": winreg.HKEY_LOCAL_MACHINE, "HKCU": winreg.HKEY_CURRENT_USER}
    for hive, path in CHILDREN:
        try:
            parent = winreg.OpenKey(roots[hive], path)
        except FileNotFoundError:
            seen[rf"key|{hive}\{path}|"] = "no key"
            continue
        with parent as key:
            for index in range(winreg.QueryInfoKey(key)[0]):
                seen[rf"key|{hive}\{path}|{winreg.EnumKey(key, index)}"] = "a key"
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, SESSION) as key:
        try:
            later = winreg.QueryValueEx(key, "PendingFileRenameOperations")[0]
        except FileNotFoundError:
            later = []
    seen["restart|the files that Windows moves as it restarts"] = json.dumps(later)
    return seen | firewall()


def firewall() -> Photo:
    """The rules of Ritmelli whole, with the id that Windows gives to each apart."""
    seen: Photo = {}
    rules: Counter[str] = Counter()
    if sys.platform != "win32":
        return seen
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, RULES) as key:
        for index in range(winreg.QueryInfoKey(key)[1]):
            name, data, _ = winreg.EnumValue(key, index)
            if "ritmelli" in f"{name}{data}".lower():
                rules[data] += 1
                seen[f"firewall|Ritmelli|the id of rule {rules.total()}"] = name
            else:
                seen[f"firewall|another|{name}"] = "a rule"
    for data, count in rules.items():
        seen[f"firewall|Ritmelli|{data}"] = f"{count} of it"
    return seen


def hashed(path: Path) -> str:
    with path.open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    return f"{path.stat().st_size} bytes, sha256 {digest}"


def sized(path: Path) -> str:
    return f"{path.stat().st_size} bytes"


def named(path: Path) -> str:
    return "a file" if os.path.isfile(path) else "a folder"


def under(label: str, root: Path, tell: Callable[[Path], str]) -> Photo:
    """Each file and folder under root. A voice goes by its place, not by its name."""
    if not root.is_dir():
        return {f"{label}|": "no folder"}
    voices = sorted(p.name for p in (root / "vozes").glob("*"))
    files: list[tuple[str, Path]] = []
    seen: Photo = {f"{label}|": "a folder"}
    for folder, folders, names in os.walk(root):
        for name in folders + names:
            path = Path(folder, name)
            parts = list(path.relative_to(root).parts)
            if parts[0] == "vozes" and len(parts) > 1:
                parts[1] = f"release {voices.index(parts[1]) + 1}"
            key = f"{label}|" + "\\".join(parts)
            if name in folders:
                seen[key] = "a folder"
            else:
                files.append((key, path))

    def one(file: tuple[str, Path]) -> str:
        try:
            return tell(file[1])
        except OSError as error:
            return f"cannot be read: {type(error).__name__}"

    with ThreadPoolExecutor(4) as pool:
        told = pool.map(one, files)
        seen |= {key: what for (key, _), what in zip(files, told, strict=True)}
    return seen


def names() -> Photo:
    env = os.environ
    seen: Photo = {}
    for folder in ("ProgramFiles", "ProgramFiles(x86)", "ProgramData"):
        for path in Path(env[folder]).iterdir():
            seen[f"name|{folder}|{path.name}"] = named(path)
    menu = r"Microsoft\Windows\Start Menu"
    seen |= under("name|the Start menu of all", Path(env["ProgramData"], menu), named)
    seen |= under("name|the Start menu of the user", Path(env["APPDATA"], menu), named)
    seen |= under("name|the desktop of all", Path(env["PUBLIC"], "Desktop"), named)
    mine = Path(env["USERPROFILE"], "Desktop")
    return seen | under("name|the desktop of the user", mine, named)


class Pc:
    """The runner, with the published setup on it."""

    def __init__(self, capture: Any) -> None:
        self.capture = capture
        self.work = Path(os.environ["RUNNER_TEMP"], new_id())
        self.app = Path(os.environ["ProgramFiles"], "Ritmelli")
        self.safe = Path(os.environ["ProgramFiles"], "RawVoiceArea")
        self.lock = Path(f"{self.safe}.lock")
        self.first: Photo = {}
        self.setups: dict[str, Path] = {}

    def say(self, text: str) -> None:
        with self.capture.global_and_fixture_disabled():
            for line in text.splitlines():
                print(f"[setup] {line}", flush=True)

    def download(self) -> None:
        file = self.work / "Ritmelli-1.1.0-setup.exe"
        log, begun = self.work / "curl.txt", time.monotonic()
        curl = ["curl.exe", "-fsSL", "--retry", "3", "-o", str(file), URL]
        code, said = finish(start(curl, log), log, 120)
        assert code == 0, said
        found = hashed(file)
        assert found == f"{SIZE} bytes, sha256 {SHA256}", found
        for name in ("tested", "published"):
            folder = self.work / name
            folder.mkdir()
            self.setups[name] = folder / file.name
            self.setups[name].write_bytes(file.read_bytes())
        self.say(
            f"SEEN the published setup: {found}, in {time.monotonic() - begun:.1f} s"
        )

    def install(self, label: str) -> None:
        log, out = self.work / f"setup-{new_id()}.log", self.work / "setup.txt"
        begun = time.monotonic()
        argv = [str(self.setups["published"]), *SILENT, f"/LOG={log}"]
        code, said = finish(start(argv, out), out, 240)
        took = time.monotonic() - begun
        lines = log.read_text("utf-8-sig", "replace").splitlines()
        voices = sum(" voices: downloading " in line for line in lines)
        checked = [line for line in lines if " aparelhos: " in line or " mic " in line]
        self.say(
            f"SEEN {label}: exit {code} in {took:.1f} s, {voices} voice files downloaded; {'; '.join(checked)} {said}"
        )
        assert code == 0, "\n".join(lines[-30:])

    def open_and_close_the_app(self, seconds: float = 0) -> None:
        """As a person does on a PC in use, with the real data folder."""
        begun, out = time.monotonic(), self.work / "app.txt"
        app = start([str(self.app / "ritmelli.exe")], out)
        opened = until(lambda: posted("focus_window") == 200, 90)
        shown_in = time.monotonic() - begun
        time.sleep(seconds)
        closed = posted("shutdown")
        ended = until(lambda: app.poll() is not None, 60)
        self.say(
            f"SEEN the app opened by hand: a window: {opened}, in {shown_in:.1f} s; shutdown answered {closed}, it ended: {ended}, exit code {app.poll()}"
        )
        assert opened and ended

    def prepare(self, hook: str, *, old_dll: bool = False) -> None:
        more = ["-Hook", hook, *(["-OldDll"] if old_dll else [])]
        self.say("SEEN " + ask("prepare", self.work, *more))

    def copy(self, name: str, without: str = "") -> Path:
        """The script with an empty Get-SilentDevices, and with one step less."""
        out = SCRIPT.with_name(f"raw_voice_area_{name}.ps1")
        more = ["-Script", str(SCRIPT), "-Out", str(out)]
        more += ["-Without", without] if without else []
        told = ask("copy", self.work, *more)
        old, new = (p.read_text("utf-8").splitlines() for p in (SCRIPT, out))
        diff = list(difflib.unified_diff(old, new, SCRIPT.name, out.name, n=0))
        self.say(f"--- the copy {out.name}: {told}\n" + "\n".join(diff))
        return out

    def photo(self, label: str) -> Photo:
        begun, out = time.monotonic(), self.work / "photo.json"
        told = ask("photo", self.work, "-Out", str(out))
        seen: Photo = json.loads(out.read_text("utf-8"))
        seen |= registry() | names() | under("app", self.app, hashed)
        local = Path(os.environ["LOCALAPPDATA"], "Ritmelli")
        seen |= under("local", local, hashed)
        seen |= under("temp", Path(os.environ["TEMP"]), sized)
        parts = Counter(key.split("|")[0] for key in seen)
        took = time.monotonic() - begun
        self.say(f"PHOTO {label}: {told}; {dict(parts)} in {took:.1f} s")
        self.keep(label, seen)
        return seen

    def keep(self, label: str, seen: Photo) -> None:
        """The first photo goes to the log whole, and each other as what it changes."""
        kept: dict[str, str | None] = {
            key: now for key, _, now in differences(self.first, seen)
        }
        self.first = self.first or seen
        text = base64.b64encode(zlib.compress(json.dumps(kept).encode(), 9)).decode()
        size = 6000
        chunks = [text[at : at + size] for at in range(0, len(text), size)]
        for number, chunk in enumerate(chunks, 1):
            self.say(f"KEEP {label}|{number}/{len(chunks)}|{chunk}")

    def compare(self, label: str, before: Photo, after: Photo) -> list[str]:
        """The names of what changed and is not in ACCEPTED, which has only what the
        setup explains, nor in WINDOWS, which has what the runner does by itself."""
        found = differences(before, after)
        for key, was, now in found:
            how = "NOT ACCEPTED"
            if key in ACCEPTED:
                how = f"accepted, {ACCEPTED[key]}"
            elif key in WINDOWS:
                how = f"of the runner, {WINDOWS[key]}"
            self.say(f"DIFFERENCE {label}: {key}: {shown(was, now)}: {how}")
        wrong = [k for k, _, _ in found if k not in ACCEPTED | WINDOWS]
        self.say(
            f"COMPARED {label}: {len(before)} and {len(after)} entries, {len(found)} differences, {len(wrong)} not accepted: {wrong}"
        )
        return wrong

    def leave(self) -> None:
        self.say(self.uninstall())
        for copy in SCRIPT.parent.glob("raw_voice_area_*.ps1"):
            copy.unlink()

    def uninstall(self) -> str:
        begun, out = time.monotonic(), self.work / "uninstall.txt"
        for name in ("ritmelli.exe", "msedgewebview2.exe"):
            kill = ["taskkill", "/F", "/T", "/IM", name]
            finish(start(kill, out), out, 20)
        uninstaller = self.app / "unins000.exe"
        if uninstaller.exists():
            finish(start([str(uninstaller), *SILENT], out), out, 60)
        until(lambda: not self.app.exists(), 60)
        away = f"Remove-Item -Recurse -Force -ErrorAction SilentlyContinue '{self.safe}', 'HKLM:\\SOFTWARE\\Ritmelli'"
        finish(start([SHELL, "-NoProfile", "-Command", away], out), out, 30)
        there = [str(p) for p in (self.app, self.safe, self.lock) if p.exists()]
        took = time.monotonic() - begun
        return (
            f"SEEN the uninstall at the end: {took:.1f} s, left: {there or 'nothing'}"
        )


def posted(command: str) -> int:
    """The status that the app answers to a command, or 0 when it does not answer."""
    address = f"http://127.0.0.1:8799/api/command/{command}"
    kind = {"Content-Type": "application/json"}
    request = urllib.request.Request(address, b"{}", kind, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=5) as answer:
            return answer.status
    except urllib.error.HTTPError as error:
        return error.code
    except OSError:
        time.sleep(0.5)
        return 0


def until(done: Callable[[], bool], seconds: float) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if done():
            return True
        time.sleep(0.05)
    return False


def differences(before: Photo, after: Photo) -> list[Difference]:
    keys = sorted(before.keys() | after.keys())
    both = ((key, before.get(key), after.get(key)) for key in keys)
    return [(key, was, now) for key, was, now in both if was != now]


def shown(was: str | None, now: str | None) -> str:
    if was and now and len(was) + len(now) > 600:
        lines = (text.replace("><", ">\n<").splitlines() for text in (was, now))
        return " ".join(difflib.unified_diff(*lines, n=0))[:1500]
    return f"[{was}] -> [{now}]"[:1500]


class Run:
    """One run of the script, with the watch that writes down what the PC does."""

    def __init__(self, pc: Pc, name: str) -> None:
        self.pc, self.name = pc, name
        self.work = pc.work / new_id()
        self.work.mkdir()
        self.log = self.work / "said.txt"
        self.watch = start(asked("watch", self.work), self.work / "watch.txt")
        self.timeline = self.work / "timeline.txt"
        assert until(self.timeline.exists, 30), read(self.work / "watch.txt")
        self.begun = time.monotonic()
        self.child: subprocess.Popen[bytes] | None = None

    def script(self, file: Path, *argv: str) -> None:
        self.child = start([*as_a_file(file), *argv], self.log)

    def window(self, argv: list[str], steps: list[list[object]]) -> None:
        plan = self.work / "plan.json"
        plan.write_text(json.dumps({"argv": argv, "steps": steps}), "utf-8")
        self.child = start([sys.executable, "-I", str(WINDOW), str(plan)], self.log)

    def marked(self, name: str, seconds: float) -> bool:
        child, there = self.child, self.work / name
        assert child is not None
        until(lambda: there.exists() or child.poll() is not None, seconds)
        return there.exists()

    def kill(self) -> str:
        assert self.child is not None
        told = ask("kill", self.work, "-Id", str(self.child.pid))
        self.child.wait(10)
        return told

    def end(self, seconds: float) -> tuple[int, str]:
        assert self.child is not None
        code, said = finish(self.child, self.log, seconds)
        self.close(f"exit code {code}", said)
        return code, said

    def close(self, code: str, said: str = "") -> None:
        took = time.monotonic() - self.begun
        (self.work / "stop-watch").write_text("")
        watch = finish(self.watch, self.work / "watch.txt", 10)[1].strip()
        lines = self.timeline.read_text("utf-8", "replace")
        self.pc.say(
            f"--- {self.name}: {code}, {took:.1f} s\n{said}\n--- the PC in it {watch}\n{lines}"
        )

    def left(self) -> list[str]:
        return [p.name for p in (self.pc.safe, self.pc.lock) if p.exists()]


def without(said: str, *wants: str) -> list[str]:
    flat = "".join(said.split())
    return [want for want in wants if "".join(want.split()) not in flat]


def both(pc: Pc) -> list[str]:
    tested, published = str(pc.setups["tested"]), str(pc.setups["published"])
    return ["-Tested", tested, "-Published", published]


@pytest.fixture(scope="module")
def pc(request: pytest.FixtureRequest) -> Iterator[Pc]:
    if bad := refusals():
        pytest.fail(f"nothing was downloaded nor installed: {'; '.join(bad)}")
    here = Pc(request.config.pluginmanager.getplugin("capturemanager"))
    own_by_administrators()
    here.work.mkdir()
    git = ["git", "hash-object", str(SCRIPT)]
    blob = subprocess.run(git, capture_output=True, text=True, cwd=ROOT, timeout=20)
    here.say(f"SEEN the blob of the script: {blob.stdout.strip()}, {SCRIPT_BLOB}")
    assert blob.stdout.strip() == SCRIPT_BLOB
    here.download()
    try:
        here.install("the published setup on the clean runner")
        here.prepare("none")
        new = here.photo("the published setup installed")
        here.open_and_close_the_app()
        used = here.photo("the app opened and closed by hand")
        here.compare("the app opened and closed by hand", new, used)
        yield here
    finally:
        here.leave()


def case(name: str, seconds: int) -> Callable[[Any], Any]:
    def marked(test: Any) -> Any:
        later = pytest.mark.skipif(name not in NOW, reason="in another push")
        return later(pytest.mark.timeout(seconds)(test))

    return marked


@case("the app by hand", 200)
def test_what_the_app_changes_when_a_person_opens_it(pc: Pc) -> None:
    pc.say("=== The photo with the app open for 70 s by hand between two")
    before, run = pc.photo("the app by hand, before"), Run(pc, "the app by hand")
    pc.open_and_close_the_app(70)
    run.close("no run")
    pc.compare("the app by hand", before, pc.photo("the app by hand, after"))


@case("the setup over itself", 200)
def test_what_a_setup_over_itself_changes(pc: Pc) -> None:
    pc.say("=== The photo with the published setup by hand between two")
    pc.prepare("none")
    before = pc.photo("the setup by hand, before")
    pc.install("the published setup over itself, by hand")
    after = pc.photo("the setup by hand, after")
    assert not pc.compare("the setup by hand", before, after)


@case("as it is", 200)
def test_the_script_byte_for_byte_stops_at_the_note(pc: Pc) -> None:
    pc.say("=== Case 1, the script as it is")
    pc.prepare("none")
    before = pc.photo("case 1, before")
    run = Run(pc, "case 1")
    run.script(SCRIPT, *both(pc))
    code, said = run.end(120)
    stop = "raw_voice_area: FAIL at note: ritmelli.exe checked no device"
    missing, left = without(said, stop), run.left()
    wrong = pc.compare("case 1", before, pc.photo("case 1, after"))
    ok = code == 1 and not missing + left + wrong
    pc.say(f"{'PASS' if ok else 'FAIL'} case 1: {code}, {missing}, {left}, {wrong}")
    assert ok


NOTE = "note: 1.1.0, the filter DLL "
INSTALLED = "setup: 1.1.0 is installed, and the audio service was down for "
NO_TARGET = (
    "raw_voice_area: FAIL at area: in 60 s the app gave the ring no target, so no "
    "filter is ready on its microphone"
)
PUTTING = "putting 1.1.0 back, which takes some minutes: do not close this window"
BACK = ("ring: gone", "back: 1.1.0, the filter DLL ", "the hook are as in the note")
SECOND = "FAIL at note: another run left its note: this one only puts the PC back"


def halfway(pc: Pc, label: str, copy: Path) -> bool:
    """The run that stops for lack of a microphone, after both setups."""
    before = pc.photo(f"{label}, before")
    run = Run(pc, label)
    run.script(copy, *both(pc))
    code, said = run.end(260)
    missing = without(said, NOTE, INSTALLED, NO_TARGET, PUTTING, *BACK)
    left = run.left()
    wrong = pc.compare(label, before, pc.photo(f"{label}, after"))
    ok = code == 1 and not missing + left + wrong
    pc.say(
        f"{'PASS' if ok else 'FAIL'} {label}: exit code {code}, missing: {missing}, left: {left}, not as before: {wrong}"
    )
    return ok


def killed(pc: Pc, label: str, copy: Path) -> bool:
    """A run that is killed with the app open. True when it left what the next needs."""
    run = Run(pc, f"{label}, the run that is killed")
    run.script(copy, *both(pc))
    opened = run.marked("the-app-is-open", 150)
    time.sleep(2)
    told = run.kill()
    code, said = run.end(20)
    missing, left = without(said, NOTE, INSTALLED), run.left()
    note = (pc.safe / "note.json").exists()
    pc.say(
        f"SEEN {label}: {told}, with the app open: {opened}, exit code {code}, missing: {missing}, note.json: {note}, left: {left}"
    )
    return opened and note and not missing


def second(pc: Pc, label: str, copy: Path) -> tuple[int, str]:
    run = Run(pc, f"{label}, the run with no argument")
    run.script(copy)
    return run.end(260)


def killed_and_back(pc: Pc, label: str, copy: Path) -> bool:
    before = pc.photo(f"{label}, before")
    died = killed(pc, label, copy)
    code, said = second(pc, label, copy)
    missing = without(said, SECOND, PUTTING, *BACK)
    left = [p.name for p in (pc.safe, pc.lock) if p.exists()]
    wrong = pc.compare(label, before, pc.photo(f"{label}, after"))
    ok = died and code == 1 and not missing + left + wrong
    pc.say(
        f"{'PASS' if ok else 'FAIL'} {label}: exit code {code}, missing: {missing}, left: {left}, not as before the first run: {wrong}"
    )
    return ok


@case("halfway", 420)
def test_a_run_that_stops_halfway_puts_the_pc_back(pc: Pc) -> None:
    pc.say("=== Case 2, it stops for lack of a microphone, with no hook before")
    pc.prepare("none")
    assert halfway(pc, "case 2", pc.copy("ci"))


@case("killed", 420)
def test_the_run_after_a_killed_one_puts_the_pc_back(pc: Pc) -> None:
    pc.say("=== Case 3, killed after it installed, with no hook before")
    pc.prepare("none")
    assert killed_and_back(pc, "case 3", pc.copy("ci"))


BEFORE = "http://127.0.0.1/before"
DLL = r"app|microfone\micfx.dll"
DIGESTS = [rf"reg|HKLM\{MIC}|_dll_sha256", rf"reg|HKLM\{MIC}|_sources"]
MANIFEST = rf"reg|HKLM\{HOOK}|Manifesto"
LEFT = "name|ProgramFiles|RawVoiceArea"


def zone_of(file: Path) -> str:
    try:
        return Path(f"{file}:Zone.Identifier").read_text("ascii")
    except FileNotFoundError:
        return "none"


@case("older DLL halfway", 420)
def test_an_older_dll_comes_back_after_a_run_that_stops_halfway(pc: Pc) -> None:
    pc.say("=== Case 4 as case 2, with an older DLL, a hook before, and a marked file")
    pc.prepare(BEFORE, old_dll=True)
    published = pc.setups["published"]
    Path(f"{published}:Zone.Identifier").write_text(MARK, "ascii", newline="")
    marks = [zone_of(file) for file in pc.setups.values()]
    pc.say(f"SEEN the marks of -Tested and of -Published before the run: {marks}")
    good = halfway(pc, "case 4, halfway", pc.copy("ci"))
    after = [zone_of(file) for file in pc.setups.values()]
    pc.say(f"SEEN the marks of -Tested and of -Published after the run: {after}")
    Path(f"{published}:Zone.Identifier").unlink()
    assert good and after == marks and marks[1].split() == MARK.split()


@case("older DLL killed", 420)
def test_an_older_dll_comes_back_after_a_killed_run(pc: Pc) -> None:
    pc.say("=== Case 4 as case 3, with an older DLL and a hook before")
    pc.prepare(BEFORE, old_dll=True)
    assert killed_and_back(pc, "case 4, killed", pc.copy("ci"))


def way_back_keys(run: Run) -> list[list[object]]:
    """Three presses in a row in the setup, one more in it, and then the keys held from
    the last seconds of the setup until the DLL step, a tenth of one, has ended."""
    names = ("in-the-setup", "the-setup-ends", "the-dll-is-back")
    setup, ends, back = (str(run.work / name) for name in names)
    steps: list[list[object]] = [["file", setup, 150], ["sleep", 1.5], ["press", 3]]
    return [*steps, ["sleep", 3], ["press", 1], ["file", ends, 150], ["hold", back, 60]]


def held(run: Run, said: str) -> tuple[bool, str]:
    """Whether the DLL step came while the keys were held, by the clock of the PC."""
    window = [line for line in said.splitlines() if line.startswith("WINDOW ")]
    times = [line.split(" ")[1].rstrip(",:") for line in window if " hold" in line]
    lines = run.timeline.read_text("utf-8", "replace").splitlines()
    back = [line.split(" ")[0] for line in lines if " _sources: " in line][1:]
    if len(times) != 2 or not back:
        return False, f"the keys were held at {times}, and _sources changed at {back}"
    hit = times[0] < back[-1] < times[1]
    return hit, f"held from {times[0]} to {times[1]}, _sources back at {back[-1]}"


def planted(pc: Pc, step: str, name: str, expected: list[str], says: list[str]) -> bool:
    """The way back without a step, and then the whole one, with Ctrl+C in it."""
    label = f"the plant without '{step}'"
    copy, plant = pc.copy("ci"), pc.copy(name, step)
    before = pc.photo(f"{label}, before")
    died = killed(pc, label, copy)
    code, said = second(pc, label, plant)
    wrong = pc.compare(label, before, pc.photo(f"{label}, after"))
    quiet = without(said, *says)
    seen = died and sorted(wrong) == sorted([*expected, LEFT])
    lines = [line for line in said.splitlines() if "back: FAIL" in line]
    pc.say(
        f"{'PASS' if seen else 'FAIL'} {label}: the photo accused {wrong}; the script, with exit code {code}, said {lines}, and not: {quiet}"
    )
    run = Run(pc, f"{label}, the whole script after it, with Ctrl+C in its way back")
    run.window(as_a_file(copy), [*way_back_keys(run), ["end", 150]])
    _, said = run.end(300)
    left = run.left()
    missing = lacks(said, SECOND, PUTTING, *BACK)
    pc.say(f"SEEN {label}, the Ctrl+C in the DLL step: {held(run, said)}")
    code_after = said.partition("WINDOW the exit code: ")[2].partition("\n")[0].strip()
    wrong = pc.compare(f"{label}, put back", before, pc.photo(f"{label}, put back"))
    good = code_after == "1" and not missing + left + wrong
    pc.say(
        f"{'PASS' if good else 'FAIL'} {label}, the whole script after it: exit code {code_after}, missing: {missing}, left: {left}, not as before: {wrong}"
    )
    return seen and good


@case("plant the DLL", 420)
def test_the_photo_accuses_a_way_back_without_the_dll(pc: Pc) -> None:
    pc.say("=== Case 6, the way back without its step of the filter DLL")
    pc.prepare(BEFORE, old_dll=True)
    says = ["back: FAIL: dll: [", *(f"back: FAIL: tree|{n}" for n in ("_s", "_d"))]
    assert planted(pc, "the filter DLL", "no_dll", [DLL, *DIGESTS], says)


@case("plant the hook", 420)
def test_the_photo_accuses_a_way_back_without_the_hook(pc: Pc) -> None:
    pc.say("=== Case 6, the way back without its step of the hook")
    pc.prepare(BEFORE, old_dll=True)
    says = ["back: FAIL: hook|Manifesto: ["]
    assert planted(pc, "the hook", "no_hook", [MANIFEST], says)


PLAIN = "'the plain script runs'; Start-Sleep 25; 'the plain script' + ' went on'"
GO = """function prompt { 'READY' + '> ' }
function go { & '%s' -Tested '%s' -Published '%s'; 'CO' + 'DE ' + $LASTEXITCODE }"""


@case("keys", 420)
def test_a_pressed_ctrl_c_does_not_cut_the_way_back(pc: Pc) -> None:
    pc.say("=== Case 7, Ctrl+C before the way back, in its setup and in its DLL step")
    pc.prepare(BEFORE, old_dll=True)
    copy, before = pc.copy("ci"), pc.photo("case 7, before")
    run = Run(pc, "case 7")
    plain = run.work / "plain.ps1"
    plain.write_text(PLAIN, "ascii")
    steps: list[list[object]] = [["text", "READY>", 60], ["type", f"& '{plain}'"]]
    steps += [["text", "the plain script runs", 20], ["sleep", 1], ["press", 1]]
    steps += [["text", "READY>", 10], ["sleep", 1], ["type", "go"]]
    opened = str(run.work / "the-app-is-open")
    steps += [["file", opened, 150], ["sleep", 3], ["press", 1], *way_back_keys(run)]
    steps += [["text", "READY>", 150], ["sleep", 1], ["type", "exit"], ["end", 20]]
    go = GO % (copy, *pc.setups.values())
    shell = [SHELL, "-NoLogo", "-NoProfile", "-ExecutionPolicy", "Bypass", "-NoExit"]
    run.window([*shell, "-Command", go], steps)
    _, said = run.end(330)
    first, _, rest = said.partition("WINDOW typed: go")
    stops = not lacks(first, "the plain script runs")
    stops = stops and bool(lacks(first, "the plain script went on"))
    missing, left = lacks(rest, NOTE, INSTALLED, PUTTING, *BACK), run.left()
    hit, when = held(run, said)
    wrong = pc.compare("case 7", before, pc.photo("case 7, after"))
    ok = stops and hit and "FAILED" not in said and not missing + left + wrong
    pc.say(
        f"{'PASS' if ok else 'FAIL'} case 7: the key stops a plain script of the same window: {stops}, the DLL step: {when}, missing: {missing}, left: {left}, not as before: {wrong}"
    )
    assert ok


@case("nothing at all", 300)
def test_what_changes_with_nothing_at_all(pc: Pc) -> None:
    pc.say("=== The photo with 200 s of nothing between two, twice as long as a case")
    before, run = pc.photo("nothing at all, before"), Run(pc, "nothing at all")
    time.sleep(200)
    run.close("no run")
    changed = pc.compare("nothing at all", before, pc.photo("nothing at all, after"))
    assert all(key.startswith("service|") for key in changed)
