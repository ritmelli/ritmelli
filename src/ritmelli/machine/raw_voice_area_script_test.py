"""installer/e2e/raw_voice_area.ps1 under the Windows PowerShell of a runner of GitHub
Actions: its refusals as a person sees them, and its pieces with names of the test. No
setup runs, and the way back is never called whole. raw_voice_area_script_test.ps1
prints a line for each thing it saw, and every line goes to the log of the job."""

import contextlib
import difflib
import hashlib
import json
import os
import secrets
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

NOW = ("plant the DLL", "plant the hook", "older DLL killed")
pytestmark = [
    pytest.mark.skipif(
        sys.platform != "win32" or os.environ.get("GITHUB_ACTIONS") != "true",
        reason="a runner of GitHub Actions with Windows",
    ),
    pytest.mark.skipif("script" not in NOW, reason="in another push"),
]


def new_id() -> str:
    return f"RitmelliTest{secrets.token_hex(4)}"


ID = new_id()
IDS = [ID]
ROOT = Path(__file__).parents[3]
SCRIPT = ROOT / "installer" / "e2e" / "raw_voice_area.ps1"
PIECES = Path(__file__).with_suffix(".ps1")
WINDOW = Path(__file__).with_name("raw_voice_area_window.py")
SHELL = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
REFUSED = "raw_voice_area: FAIL at note: "
NO_SETUPS = REFUSED + "give two setups: -Tested <setup> -Published"
NOT_INSTALLED = REFUSED + "Ritmelli is not installed"
FAKE = r"""
import os
import sys
import threading
import time
from pathlib import Path

import numpy as np

from ritmelli.machine import mic_slots
from ritmelli.machine.installed import FILTER_CLSID, LFX
from ritmelli.machine.mic_slots_test import Registry
from ritmelli.ports.sound_device import wasapi

MIC = "{A1B2C3D4-E5F6-4711-8899-AABBCCDDEEFF}"
wasapi.capture_names = lambda: {MIC.lower(): "A MIC"}
mic_slots.winreg = sys.modules["winreg"] = registry = Registry()
registry.mic({LFX: FILTER_CLSID}, MIC)


def query_hostapis():
    return [{"name": "MME"}, {"name": "Windows WASAPI"}]


def query_devices():
    rows = [("A MIC", 0, 2), ("A MIC", 1, 0), ("A MIC", 1, 2)]
    return [{"name": n, "hostapi": a, "max_input_channels": c} for n, a, c in rows]


def WasapiSettings(exclusive=False, auto_convert=False):
    return "shared" if auto_convert and not exclusive else "not as the app"


class InputStream:
    def __init__(self, rate, size, device, channels, dtype, *, extra_settings, callback):
        got = rate, size, device, channels, dtype, extra_settings
        if got != (48000, 960, 2, 2, "float32", "shared"):
            raise ValueError(f"opened with {got}")
        self.callback, self.over = callback, False

    def __enter__(self):
        Path(os.environ["RITMELLI_TEST_MIC"]).write_text(str(os.getpid()))
        threading.Thread(target=self.run, daemon=True).start()

    def __exit__(self, *_):
        self.over = True

    def run(self):
        sent = 0
        while not self.over:
            t = (np.arange(960) + 960 * sent) / 48000
            one = 0.1 * np.sin(2 * np.pi * 880 * t)
            self.callback(np.stack([one, one], axis=1).astype(np.float32), 960, None, None)
            sent += 1
            time.sleep(0.02)
"""
PRESS = r"""
import ctypes
import subprocess
import sys
import time
from pathlib import Path

k = ctypes.WinDLL("kernel32", use_last_error=True)
sys.stdout.reconfigure(errors="replace")
holding, *argv = sys.argv[1:]
k.SetConsoleCtrlHandler(None, False)
child = subprocess.Popen(argv, creationflags=subprocess.CREATE_NEW_CONSOLE)
end = time.monotonic() + 45
while not Path(holding).exists() and child.poll() is None and time.monotonic() < end:
    time.sleep(0.1)
print("PRESS the loop runs:", Path(holding).exists(), "exit:", child.poll())
time.sleep(2)
k.FreeConsole()
attached = k.AttachConsole(child.pid)
print("PRESS attached to its console:", bool(attached), ctypes.get_last_error())
k.SetConsoleCtrlHandler(None, True)
sent, pressed = k.GenerateConsoleCtrlEvent(0, 0), time.monotonic()
print("PRESS sent the Ctrl+C:", bool(sent), ctypes.get_last_error())
try:
    code = child.wait(45)
except subprocess.TimeoutExpired:
    code = "none, it still ran after 45 s"
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(child.pid)])
print(f"PRESS it ended {time.monotonic() - pressed:.1f} s after it, with the code", code)
k.CreateFileW.restype = ctypes.c_void_p
name = ctypes.c_wchar_p("CONOUT$")
screen = ctypes.c_void_p(k.CreateFileW(name, 0xC0000000, 3, None, 3, 0, None))
info = (ctypes.c_short * 11)()
k.GetConsoleScreenBufferInfo(screen, info)
width, last = info[0], info[3]
print(f"PRESS the console has {width} columns, and the cursor is at line {last}")
for row in range(last + 1):
    text, read = ctypes.create_unicode_buffer(width + 1), ctypes.c_ulong()
    at = ctypes.c_ulong(row << 16)
    k.ReadConsoleOutputCharacterW(screen, text, width, at, ctypes.byref(read))
    print("SCREEN|" + text.value.rstrip())
"""

Say = Callable[[str], None]
Run = Callable[..., tuple[int, str]]


@pytest.fixture
def say(capfd: pytest.CaptureFixture[str]) -> Say:
    def tell(text: str) -> None:
        with capfd.disabled():
            for line in text.splitlines():
                print(f"[script] {line}", flush=True)

    return tell


def read(log: Path) -> str:
    return log.read_bytes().decode("cp437")


def stop(child: subprocess.Popen[bytes]) -> None:
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(child.pid)], check=False)


def start(
    argv: list[str], log: Path, flags: int = 0, **more: str
) -> subprocess.Popen[bytes]:
    env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
    env.pop("VIRTUAL_ENV", None)
    with log.open("wb") as out:
        return subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
            env=env | more,
            creationflags=flags,
        )


def finish(
    child: subprocess.Popen[bytes], log: Path, seconds: float
) -> tuple[int, str]:
    try:
        code = child.wait(seconds)
    except subprocess.TimeoutExpired:
        stop(child)
        code = -1
    said = read(log)
    return code, said + (f"\nFAIL it still ran after {seconds} s" if code == -1 else "")


def pieces(part: str, work: Path, name: str = ID) -> list[str]:
    named = ["-Part", part, "-Script", str(SCRIPT), "-Work", str(work), "-Id", name]
    return [
        SHELL,
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(PIECES),
        *named,
    ]


def run(part: str, work: Path, seconds: float, **more: str) -> tuple[int, str]:
    log = work / f"{part}.txt"
    return finish(start(pieces(part, work), log, **more), log, seconds)


def script(work: Path, *argv: str) -> tuple[int, str]:
    log = work / "script.txt"
    as_a_person = [
        SHELL,
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(SCRIPT),
    ]
    return finish(start([*as_a_person, *argv], log), log, 40)


def lock() -> Path:
    return Path(os.environ["ProgramFiles"], "RawVoiceArea.lock")


def changed(before: str, after: str) -> list[str]:
    lines = difflib.unified_diff(before.splitlines(), after.splitlines(), n=0)
    return list(lines)


def failures(code: int, said: str) -> list[str]:
    bad = [line for line in said.splitlines() if line.startswith("FAIL")]
    return bad or ([f"exit {code}: {said[-1500:]}"] if code else [])


@pytest.fixture(scope="module", autouse=True)
def clean_runner(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    found = [
        str(path)
        for name in ("Ritmelli*", "RawVoiceArea*")
        for path in Path(os.environ["ProgramFiles"]).glob(name)
    ]
    if sys.platform == "win32":
        import winreg

        with contextlib.suppress(FileNotFoundError):
            winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Ritmelli").Close()
            found.append(r"HKLM\SOFTWARE\Ritmelli")
    if found:
        pytest.fail(f"this runner already has {', '.join(found)}: nothing ran")
    yield
    folder = tmp_path_factory.mktemp("clean")
    logs = {name: folder / f"{name}.txt" for name in IDS}
    cleaners = {name: start(pieces("clean", folder, name), logs[name]) for name in IDS}
    left = [failures(*finish(cleaners[name], logs[name], 60)) for name in IDS]
    assert not any(left), left


@pytest.mark.timeout(60)
def test_windows_powershell_parses_the_three_scripts(tmp_path: Path, say: Say) -> None:
    code, said = run("parser", tmp_path, 45)
    say("=== 1. the parser\n" + said)
    assert not failures(code, said)
    assert "SEEN Windows PowerShell 5.1." in said


@pytest.mark.timeout(170)
def test_a_start_with_no_setup_or_no_ritmelli_changes_nothing(
    tmp_path: Path, say: Say
) -> None:
    say("=== 2. the refusals of the start")
    files = [tmp_path / "tested.exe", tmp_path / "published.exe"]
    for file in files:
        file.write_text("a file that is no setup")
    two = ["-Tested", str(files[0]), "-Published", str(files[1])]
    before = run("pc", tmp_path, 40)[1]
    bad: list[str] = []
    for label, argv, want in (
        ("no argument", [], NO_SETUPS),
        ("two files, and no Ritmelli", two, NOT_INSTALLED),
    ):
        code, said = script(tmp_path, *argv)
        flat = " ".join(said.split())
        ok = code == 1 and " ".join(want.split()) in flat and not lock().exists()
        say(
            f"{'PASS' if ok else 'FAIL'} {label}: exit {code}, the lock is there: {lock().exists()}, it said: {flat}"
        )
        bad += [] if ok else [label]
    diff = changed(before, run("pc", tmp_path, 40)[1])
    count = len(before.splitlines())
    say(
        f"{'FAIL' if diff else 'PASS'} Program Files and the registry before and after, {count} lines: {diff or 'the same'}"
    )
    assert not bad and not diff and count > 50


@pytest.mark.timeout(200)
def test_a_run_is_refused_while_another_holds_the_lock(
    tmp_path: Path, say: Say
) -> None:
    say("=== 3. the lock")
    log = tmp_path / "hold.txt"
    holder = start(pieces("hold-lock", tmp_path), log)
    end = time.monotonic() + 30
    while not (tmp_path / "held").exists() and time.monotonic() < end:
        time.sleep(0.1)
    try:
        assert (tmp_path / "held").exists(), read(log)
        before = run("pc", tmp_path, 40)[1]
        code, said = script(tmp_path)
        diff = changed(before, run("pc", tmp_path, 40)[1])
        held = lock().exists() and holder.poll() is None
    finally:
        holder.kill()
        holder.wait(5)
    flat = " ".join(said.split())
    refused = (
        code == 1 and "being used by another process" in flat and REFUSED not in flat
    )
    say(
        f"{'PASS' if refused and held and not diff else 'FAIL'} while another process holds it: exit {code}, held to the end: {held}, changed: {diff or 'nothing'}, it said: {flat}"
    )
    end = time.monotonic() + 5
    while lock().exists() and time.monotonic() < end:
        time.sleep(0.05)
    gone = not lock().exists()
    code, said = script(tmp_path)
    flat = " ".join(said.split())
    again = code == 1 and NO_SETUPS in flat and gone and not lock().exists()
    say(
        f"{'PASS' if again else 'FAIL'} after that process was killed: the lock went with it: {gone}, exit {code}, it said: {flat}"
    )
    assert refused and held and not diff and again


@pytest.mark.timeout(390)
def test_the_functions_alone(tmp_path: Path, say: Say) -> None:
    say("=== 4. the functions alone")
    bad: list[str] = []
    parts = (("maps", 90), ("hashes", 20), ("note", 120), ("uv", 60), ("mark", 90))
    for part, seconds in parts:
        work = tmp_path / part
        work.mkdir()
        code, said = run(part, work, seconds)
        say(f"--- {part}\n{said}")
        bad += failures(code, said)
        if part == "hashes":
            accents = ["Microfone (\u00c1udio USB)", "\u00edm\u00e3", "Zebra", "abc"]
            cases = {
                "one": ["abc"],
                "many": ["b", "a", "C", "B"],
                "none": [],
                "accents": accents,
            }
            for name, lines in cases.items():
                sha = hashlib.sha256("\n".join(sorted(lines)).encode()).digest()
                ok = f"HASH {name} {sha.hex('-').upper()}" in said.splitlines()
                say(
                    f"{'PASS' if ok else 'FAIL'} Get-Sha of {name}: the hash of Python for the same lines, sorted"
                )
                bad += [] if ok else [f"Get-Sha of {name}"]
    assert not bad


@pytest.mark.timeout(310)
def test_the_calls_that_need_windows(tmp_path: Path, say: Say) -> None:
    say(
        "=== 5. the event log, the watch, the check of the devices, the hook and the child"
    )
    hang, mic, more = tmp_path / "hang", tmp_path / "mic", tmp_path / "windows"
    for folder in (hang, mic, more, tmp_path / "py"):
        folder.mkdir()
    hanging = start(pieces("hang", hang), hang / "hang.txt")
    (tmp_path / "py" / "sounddevice.py").write_text(FAKE)
    fake = {"PYTHONPATH": str(tmp_path / "py"), "RITMELLI_TEST_MIC": str(mic / "pid")}
    code, said = run("windows", more, 80)
    say(said)
    bad = failures(code, said)
    code, said = run("mic", mic, 60, **fake)
    say(said)
    bad += failures(code, said)
    holder = start(pieces("hold-mic", mic), mic / "hold.txt", **fake)
    end = time.monotonic() + 40
    while (
        not (mic / "ids").exists() and holder.poll() is None and time.monotonic() < end
    ):
        time.sleep(0.1)
    opened = (mic / "ids").exists()
    holder.kill()
    holder.wait(5)
    code, said = (
        run("after-the-kill", mic, 40)
        if opened
        else (1, "FAIL the child never opened: " + read(mic / "hold.txt"))
    )
    say(said)
    bad += failures(code, said)
    code, said = finish(hanging, hang / "hang.txt", 80)
    say(said)
    assert not bad + failures(code, said)


PLAIN = """
try { $null = New-Item "$PSScriptRoot\\holding"; Start-Sleep 60 }
finally { Write-Host 'the finally of a plain file ran' }
exit 1
"""


def pressed(
    work: Path, argv: list[str], at: str = "holding", **more: str
) -> tuple[str, str]:
    log = work / "press.txt"
    press = [sys.executable, "-I", "-c", PRESS, str(work / at), *argv]
    _, said = finish(start(press, log, **more), log, 110)
    code = said.partition("with the code ")[2].partition("\n")[0].strip()
    return code, said


def lacks(said: str, *wants: str) -> list[str]:
    lines = [each[7:] for each in said.splitlines() if each.startswith("SCREEN|")]
    screen = "".join(lines).replace(" ", "")
    return [want for want in wants if want.replace(" ", "") not in screen]


@pytest.mark.timeout(300)
def test_a_ctrl_c_still_runs_the_finally_to_its_end(tmp_path: Path, say: Say) -> None:
    say("=== 6. Ctrl+C, in a console of its own")
    (tmp_path / "py").mkdir()
    (tmp_path / "py" / "sounddevice.py").write_text(FAKE)
    always = (
        "the loop runs",
        "the child after the Ctrl+C: -",
        "putting 1.1.3 back, which takes some minutes: do not close this window",
        "ring: the permission and the target read 0 and 0",
    )
    ends = {
        "back": ("back: 1.1.3, the filter DLL ", "the hook are as in the note"),
        "not back": (
            "back: FAIL: the test: one thing is not back",
            "raw_voice_area: the PC is not as it was: run this again",
        ),
    }
    bad: list[str] = []
    for case, end in ends.items():
        work = tmp_path / case.replace(" ", "-")
        work.mkdir()
        fake = {
            "PYTHONPATH": str(tmp_path / "py"),
            "RITMELLI_TEST_MIC": str(work / "pid"),
            "RITMELLI_TEST_CASE": case,
        }
        code, said = pressed(work, pieces("ctrl-c", work), **fake)
        say(f"--- the PC {case}\n{said}")
        missing = lacks(said, *always, *end)
        note = (work / "proof" / "note.json").exists()
        ok = not missing and note == (case == "not back")
        say(
            f"{'PASS' if ok else 'FAIL'} the PC {case}: missing: {missing}, note: {note}"
        )
        say(f"SEEN the exit code after a Ctrl+C, with the PC {case}: {code}")
        bad += [] if ok else [case]
        if case == "back":
            after, told = run("after-the-ctrl-c", work, 30, **fake)
            say(told)
            bad += failures(after, told)
    plain = tmp_path / "plain.ps1"
    plain.write_text(PLAIN)
    argv = [SHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(plain)]
    code, said = pressed(tmp_path, argv)
    ran = not lacks(said, "the finally of a plain file ran")
    say(
        f"SEEN a plain file whose last line is exit 1: finally: {ran}, exit code: {code}"
    )
    assert not bad


BEFORE = [("holding", 1)]
INSIDE = [("in-the-setup", 1), ("in-the-dll", 3), ("app/asked.txt", 1)]
WAY_BACK = (
    "putting 1.1.3 back, which takes some minutes: do not close this window",
    "the stub of the setup starts",
    "the stub of the setup ended, and its child exited with 0",
    "the stub of the DLL ended",
    "the stub of the audio ended",
    "ring: gone",
)
BACK = ("back: 1.1.3, the filter DLL ", "the hook are as in the note")
NOT_BACK = (
    "back: FAIL: tree|_sources: [String:digest-old] -> [String:other]",
    "raw_voice_area: the PC is not as it was: run this again",
)
GO = """function prompt { 'READY' + '> ' }
function go([string]$Part) { & '%s' -Part $Part -Script '%s' -Work '%s' -Id '%s'; 'CO' + 'DE ' + $LASTEXITCODE }"""


def presses(work: Path, places: list[tuple[str, int]]) -> list[list[object]]:
    steps: list[list[object]] = []
    for marker, times in places:
        steps += [["file", str(work / marker), 90], ["sleep", 0.7], ["press", times]]
    return steps


class Case:
    """A run of the way back in a folder and with names of its own."""

    def __init__(self, folder: Path, name: str, case: str) -> None:
        self.name, self.case, self.id = name, case, new_id()
        IDS.append(self.id)
        self.work = folder / self.id
        self.work.mkdir()
        self.log = self.work / "said.txt"
        self.back = "not back" not in case
        self.child: subprocess.Popen[bytes] | None = None

    def run(self, argv: list[str], flags: int = 0) -> None:
        self.child = start(argv, self.log, flags, RITMELLI_TEST_CASE=self.case)

    def window(self, argv: list[str], steps: list[list[object]]) -> None:
        plan = self.work / "plan.json"
        plan.write_text(json.dumps({"argv": argv, "steps": steps}), "utf-8")
        self.run([sys.executable, "-I", str(WINDOW), str(plan)])

    def said(self, seconds: float) -> tuple[int, str]:
        assert self.child is not None
        return finish(self.child, self.log, seconds)

    def left(self) -> str:
        """What it leaves: the note only when the PC is not back, and never the lock."""
        note = (self.work / "proof" / "note.json").exists()
        lock_there = (self.work / "proof.lock").exists()
        wrong = note == self.back or lock_there
        return f"note {note}, lock {lock_there}" + (": FAILED" if wrong else "")


def ended_with(said: str) -> str:
    return said.partition("WINDOW the exit code: ")[2].partition("\n")[0].strip()


@pytest.mark.timeout(420)
def test_a_ctrl_c_in_the_way_back_is_a_key_like_another(
    tmp_path: Path, say: Say
) -> None:
    say("=== 7. Ctrl+C in the way back, as a key in a console of its own")
    bad: list[str] = []
    codes: dict[str, str] = {}
    table = (
        ("before the way back, the PC back", "loop", BEFORE, None),
        ("before the way back, the PC not back", "loop not back", BEFORE, None),
        ("inside the way back, the PC back", "throw", INSIDE, "1"),
        ("inside the way back, the PC not back", "throw not back", INSIDE, "2"),
        ("before and inside, the PC back", "loop", BEFORE + INSIDE, None),
        ("before and inside, the PC not back", "loop not back", BEFORE + INSIDE, None),
    )
    cases = [Case(tmp_path, name, case) for name, case, _, _ in table]
    for one, (_, _, places, _) in zip(cases, table, strict=True):
        steps = [*presses(one.work, places), ["end", 90]]
        one.window(pieces("way-back", one.work, one.id), steps)
    for one, (_, _, _, wanted) in zip(cases, table, strict=True):
        _, said = one.said(200)
        end = BACK if one.back else NOT_BACK
        failed = () if one.case.startswith("loop") else ("area: FAIL: the area is not",)
        missing = lacks(said, *WAY_BACK, *end, *failed)
        codes[one.name] = code = ended_with(said)
        left = one.left()
        ok = not missing and "FAILED" not in said + left
        ok = ok and (wanted is None or code == wanted)
        say(f"--- a Ctrl+C {one.name}\n{said}")
        say(
            f"{'SEEN' if ok else 'FAIL'} a Ctrl+C {one.name}: missing: {missing}, left: {left}, exit code {code}"
        )
        bad += [] if ok else [one.name]
    say(
        "SEEN the exit codes of -File after a Ctrl+C "
        + "; ".join(f"{name}: {code}" for name, code in codes.items())
    )
    assert not bad


def typed(one: Case) -> list[str]:
    go = GO % (PIECES, SCRIPT, one.work, one.id)
    window = [SHELL, "-NoLogo", "-NoProfile", "-ExecutionPolicy", "Bypass"]
    return [*window, "-NoExit", "-Command", go]


AGAIN: list[list[object]] = [["sleep", 2], ["type", "go second-run"]]
OUT: list[list[object]] = [["sleep", 1], ["type", "exit"], ["end", 20]]
WAIT = "Start-Sleep 25; 'slept' + ' on'"
PLAIN_KEY = "'the plain script runs'; Start-Sleep 25; 'the plain script' + ' went on'"


def stopped_the_plain_one(said: str) -> bool:
    before = said.partition("WINDOW typed: go way-back")[0]
    went_on = not lacks(before, "the plain script went on")
    return not lacks(before, "the plain script runs") and not went_on


@pytest.mark.timeout(420)
def test_a_window_is_used_again_after_a_ctrl_c_in_the_way_back(
    tmp_path: Path, say: Say
) -> None:
    say("=== 8. The same window again, and without the line that makes a Ctrl+C a key")
    window = Case(tmp_path, "a window that is used again", "throw")
    cut = Case(tmp_path, "the same without the line of the key", "throw no key")
    plain = tmp_path / "plain.ps1"
    plain.write_text(PLAIN_KEY)
    begin: list[list[object]] = [["text", "READY>", 60], ["type", f"& '{plain}'"]]
    begin += [["text", "the plain script runs", 20], ["sleep", 1], ["press", 1]]
    begin += [["text", "READY>", 10], ["sleep", 1], ["type", "go way-back"]]
    first: list[list[object]] = [*presses(window.work, INSIDE), ["text", "CODE ", 90]]
    second: list[list[object]] = [*AGAIN, ["text", "CODE ", 60], ["sleep", 2]]
    third: list[list[object]] = [["type", WAIT], ["sleep", 3], ["press", 1]]
    third += [["text", "READY>", 10]]
    window.window(typed(window), [*begin, *first, *second, *third, *OUT])
    first = [*presses(cut.work, INSIDE[:1]), ["text", "READY>", 60]]
    cut.window(typed(cut), [*begin, *first, *AGAIN, ["text", "READY>", 90], *OUT])

    _, said = window.said(240)
    one, _, rest = said.partition("WINDOW typed: go second-run")
    two, _, three = rest.partition(f"WINDOW typed: {WAIT}")
    missing = lacks(one, *WAY_BACK, *BACK, "raw_voice_area: FAIL at area", "CODE 1")
    missing += lacks(two, NO_SETUPS, "CODE 1")
    refused = not lacks(two, "being used by another process")
    ends = bool(three) and bool(lacks(three, "slept on"))
    left = window.left()
    stops = stopped_the_plain_one(said)
    good = not missing and not refused and ends and "FAILED" not in said + left
    say(
        f"--- {window.name}\n{said}\n{'SEEN' if good else 'FAIL'} {window.name}: first the key stops a plain script: {stops}; then the way back, with 5 of them, three in a row: missing: {missing}, left: {left}, the second run was refused by the lock: {refused}, a Ctrl+C ends a command of the window again: {ends}"
    )

    _, said = cut.said(240)
    one, _, two = said.partition("WINDOW typed: go second-run")
    stops = stops and stopped_the_plain_one(said)
    began = not lacks(one, "the stub of the setup starts") and "FAILED" not in said
    was_cut = bool(lacks(one, "the stub of the DLL ended")) and bool(lacks(one, *BACK))
    refused = not lacks(two, "being used by another process")
    say(
        f"--- {cut.name}\n{said}\n{'SEEN' if began and was_cut else 'FAIL'} {cut.name}, so the test sees a way back that is cut: {was_cut}; the next run in that window was refused by the lock: {refused}"
    )
    assert stops and good and began and was_cut


@pytest.mark.timeout(420)
def test_the_way_back_with_no_console_and_after_a_signal(
    tmp_path: Path, say: Say
) -> None:
    say("=== 9. No console, the input redirected, and a signal of another program")
    bad: list[str] = []
    alone = Case(tmp_path, "no console", "throw no console")
    redirected = Case(tmp_path, "the input redirected", "throw")
    signal = Case(tmp_path, "a signal of another program", "throw")
    alone.run(pieces("way-back", alone.work, alone.id))
    redirected.run(pieces("way-back", redirected.work, redirected.id))
    press = [sys.executable, "-I", "-c", PRESS, str(signal.work / "in-the-setup")]
    signal.run([*press, *pieces("way-back", signal.work, signal.id)])
    for one in (alone, redirected):
        code, said = one.said(120)
        flat = "".join(said.split())
        wants = (*WAY_BACK, *BACK, "raw_voice_area: FAIL at area")
        missing = [want for want in wants if want.replace(" ", "") not in flat]
        left = one.left()
        ok = code == 1 and not missing and "FAILED" not in left
        say(
            f"--- {one.name}\n{said}\n{'SEEN' if ok else 'FAIL'} {one.name}: exit code {code}, missing: {missing}, left: {left}"
        )
        bad += [] if ok else [one.name]
    plain, log = tmp_path / "detached.ps1", tmp_path / "detached.txt"
    plain.write_text("$null = New-Item \"$PSScriptRoot\\ran\"; 'a plain script ran'")
    detached_process = 0x00000008
    argv = [SHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(plain)]
    code, said = finish(start(argv, log, detached_process), log, 30)
    ran = (tmp_path / "ran").exists()
    say(
        f"SEEN a plain script of one line, started with DETACHED_PROCESS: it ran: {ran}, exit code {code}, it said: '{said.strip()}'"
    )
    _, said = signal.said(120)
    code = said.partition("with the code ")[2].partition("\n")[0].strip()
    whole = not lacks(said, *WAY_BACK, *BACK)
    note = (signal.work / "proof" / "note.json").exists()
    say(
        f"--- {signal.name}\n{said}\nSEEN {signal.name}, by GenerateConsoleCtrlEvent and not by a key, in the way back: it went on to its end: {whole}, the note is there: {note}, exit code {code}"
    )
    assert not bad
