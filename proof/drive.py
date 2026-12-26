"""Throwaway proof. Opens the app on a draft data folder, does to its window what Windows, a crash or a person does, and reads the journal it leaves."""

import contextlib
import ctypes
import faulthandler
import json
import os
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.error
import urllib.request
from ctypes import wintypes
from pathlib import Path

SITE = "http://127.0.0.1:8799"
WM_NCHITTEST, WM_SYSCOMMAND, SC_CLOSE = 0x84, 0x112, 0xF060
STUCK_S = 300
MARKS = ("renderer", "gpu", "unresponsive")
RENDERER = (("renderer", "renderer", 1),)
GPU = (("gpu-process", "gpu", 1), ("renderer", "renderer", 0xC0000005))
UTILITY = (("utility", None, 0xC0000005),)

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32.SendMessageTimeoutW.argtypes = [
    wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t,
    wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t),
]  # fmt: skip
user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
EACH = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
wrong: list[str] = []
usual: set[str] = set()


def say(*what: object) -> None:
    print(time.strftime("%H:%M:%S", time.gmtime()), *what, flush=True)


def check(what: str, ok: object) -> None:
    print(f"  {'ok   ' if ok else 'WRONG'} {what}", flush=True)
    if not ok:
        wrong.append(what)


def until(seconds: float, done):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if got := done():
            return got
        time.sleep(0.25)
    return None


def titled() -> list[tuple[int, int]]:
    """The handle and the process of each visible window of the app."""
    found = []

    def one(hwnd, _):
        text = ctypes.create_unicode_buffer(64)
        user32.GetWindowTextW(hwnd, text, 64)
        if text.value == "Ritmelli" and user32.IsWindowVisible(hwnd):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            found.append((hwnd, pid.value))
        return True

    user32.EnumWindows(EACH(one), 0)
    return found


def processes() -> dict[int, dict]:
    asked = "Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId,Name,CommandLine,@{n='At';e={$_.CreationDate.ToFileTimeUtc()}} | ConvertTo-Json -Compress"
    out = subprocess.run(["powershell", "-NoProfile", "-Command", asked], capture_output=True, encoding="utf-8", errors="replace", check=True, timeout=60)
    return {each["ProcessId"]: each for each in json.loads(out.stdout)}


def under(all_: dict[int, dict], pid: int) -> list[dict]:
    """The processes that this one opened, and theirs. Windows gives the id of a process that ended to a new one, so ids alone can go round in a circle: each is seen once, and none is older than its parent."""
    found, todo, seen = [], [pid], {pid}
    while todo:
        now = todo.pop()
        since = (all_.get(now) or {}).get("At") or 0
        for each in all_.values():
            if each["ParentProcessId"] == now and each["ProcessId"] not in seen and (each["At"] or 0) >= since:
                seen.add(each["ProcessId"])
                found.append(each)
                todo.append(each["ProcessId"])
    return found


def kind_of(process: dict) -> str:
    line = process["CommandLine"] or ""
    return line.partition("--type=")[2].split(" ")[0] if "--type=" in line else "browser"


def post(name: str) -> int:
    asked = urllib.request.Request(f"{SITE}/api/command/{name}", b"{}", {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(asked, timeout=5) as answer:
            return answer.status
    except urllib.error.HTTPError as error:
        return error.code
    except OSError:
        return 0


def answers() -> bool:
    try:
        with urllib.request.urlopen(f"{SITE}/api/contract", timeout=5) as answer:
            return answer.status == 200
    except OSError:
        return False


class App:
    def __init__(self, name: str, command: list[str], tree: Path | None, more: dict[str, str] | None = None, taken: str | None = None, at_once: bool = False) -> None:
        say(f"---- {name}")
        faulthandler.dump_traceback_later(STUCK_S, exit=True, file=sys.stdout)
        self.draft = Path(tempfile.mkdtemp(prefix="draft-", dir=os.environ["RUNNER_TEMP"]))
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        for name_, folder in (("LOCALAPPDATA", "local"), ("XDG_CACHE_HOME", "cache")):
            (self.draft / folder).mkdir()
            env[name_] = str(self.draft / folder)
        if taken:
            (self.draft / "local" / "Ritmelli").mkdir()
            (self.draft / "local" / "Ritmelli" / taken).write_text("a file")
        if tree:
            env["PYTHONPATH"] = str(tree / "src")
        env |= more or {}
        if titled() or answers():
            raise RuntimeError("an app is already open")
        self.opened = subprocess.Popen(command, env=env, cwd=tree or Path(command[0]).parent, creationflags=subprocess.DETACHED_PROCESS)
        stop = time.monotonic() + 90
        while not (found := titled()) and time.monotonic() < stop:
            time.sleep(0.005 if at_once else 0.25)
        if not found:
            raise RuntimeError(f"no window in 90 s; exit {self.opened.poll()}\n{self.err()}")
        [(self.hwnd, self.pid)] = found
        self.shown = time.monotonic()
        if at_once:
            return
        all_ = processes()
        if self.pid != self.opened.pid and self.pid not in {p["ProcessId"] for p in under(all_, self.opened.pid)}:
            raise RuntimeError("the window is of another process")
        if not until(60, lambda: post("focus_window") == 200):
            raise RuntimeError("the app does not see its window")
        say(f"open: pid {self.pid}, window {self.hwnd:#x}, answers {answers()}, run.err there: {self.logs('run.err').exists()}")

    def logs(self, name: str) -> Path:
        return self.draft / "local" / "Ritmelli" / "logs" / name

    def err(self) -> str:
        with contextlib.suppress(OSError):
            return self.logs("run.err").read_text("utf-8", "replace")
        return ""

    def journal(self) -> list[dict]:
        with contextlib.suppress(OSError):
            return [json.loads(line) for line in self.logs("diagnostics.jsonl").read_text("utf-8").splitlines()]
        return []

    def show(self) -> list[dict]:
        told = self.journal()
        print(f"  diagnostics.jsonl, {len(told)} lines:")
        for each in told:
            if each.get("code") != "proof.burst":
                print(f"    {json.dumps(each)[:900]}")
        return told

    def page(self) -> list[dict]:
        """The processes of WebView2 of this app, once its page has a renderer."""

        def there() -> list[dict]:
            mine = [p for p in under(processes(), self.pid) if p["Name"].lower() == "msedgewebview2.exe"]
            return mine if any(kind_of(p) == "renderer" for p in mine) else []

        found = until(40, there) or []
        time.sleep(4)
        return there() if found else []

    def send(self, message: int, wparam: int, lparam: int = 0) -> tuple[bool, int]:
        answer = ctypes.c_size_t(0)
        sent = user32.SendMessageTimeoutW(self.hwnd, message, wparam, lparam, 0, 30000, ctypes.byref(answer))
        return bool(sent), answer.value

    def shape(self) -> dict[str, int]:
        """How far the page starts under the top of the window, and what Windows finds 12 px under that top."""
        box, corner = wintypes.RECT(), wintypes.POINT(0, 0)
        user32.GetWindowRect(self.hwnd, ctypes.byref(box))
        user32.ClientToScreen(self.hwnd, ctypes.byref(corner))
        x, y = box.left + 200, box.top + 18
        _, hit = self.send(WM_NCHITTEST, 0, (y << 16) | (x & 0xFFFF))
        return {"page_under_top": corner.y - box.top, "maximized": int(bool(user32.IsZoomed(self.hwnd))), "caption": user32.GetSystemMetrics(4), "hit": hit}

    def gone(self, how: str) -> None:
        began = time.monotonic()
        try:
            code = self.opened.wait(60)
        except subprocess.TimeoutExpired:
            self.opened.kill()
            kill(self.pid, 1)
            check(f"the app closes after {how}", False)
            return
        check(f"the app closes after {how}: exit {code}, {time.monotonic() - began:.1f} s later", code == 0)
        until(20, lambda: not titled() and not answers())

    def x(self) -> None:
        """What the X of a window of Windows sends."""
        user32.PostMessageW(self.hwnd, WM_SYSCOMMAND, SC_CLOSE, 0)
        self.gone("SC_CLOSE")


def kill(pid: int, code: int) -> bool:
    handle = kernel32.OpenProcess(1, False, pid)
    if not handle:
        return False
    done = kernel32.TerminateProcess(handle, code)
    kernel32.CloseHandle(handle)
    return bool(done)


def faults_of(told: list[dict]) -> list[dict]:
    """The faults of the window. A fault of any other place is said, and is wrong when it is not of the sound devices, which this machine does not have."""
    others = sorted({each["where"] for each in told if each["kind"] == "fault" and not each["where"].startswith("window.")})
    say("places with a fault that is not of the window:", others)
    check("the other faults are only of the sound devices", set(others) <= {"devices_at_start", "open_devices"} | usual)
    return [each for each in told if each["kind"] == "fault" and each["where"].startswith("window.")]


def children(told: list[dict]) -> list[dict]:
    return [each for each in told if each["kind"] == "child" and each["process"] == "page"]


def cause(told: list[dict]) -> str | None:
    ends = [each for each in told if each["kind"] == "end"]
    return ends[-1]["cause"] if ends else None


def killed(name: str, command, tree, base: bool, kinds) -> None:
    app = App(f"{name}: {', '.join(f'{k} ended with {c:#x}' for k, _, c in kinds)}", command, tree)
    for kind, field, code in kinds:
        there = app.page()
        say("processes of the page:", [(p["ProcessId"], kind_of(p), (p["CommandLine"] or "").partition("--utility-sub-type=")[2].split(" ")[0]) for p in there])
        mine = [p for p in there if kind_of(p) == kind]
        if field is None:
            mine = sorted(mine, key=lambda p: "NetworkService" not in (p["CommandLine"] or ""))[:1]
        done = [kill(p["ProcessId"], code) for p in mine]
        say(f"ended with {code:#x}, of type {kind}: {[p['ProcessId'] for p in mine]} {done}")
        check(f"there was one {kind} to end", done == [True])
        time.sleep(8)
    check("the app stays open", app.opened.poll() is None and answers() and titled())
    app.x()
    told = app.show()
    page = children(told)
    if base:
        check("no child line of page", not page)
    else:
        say(f"child lines of page: {len(page)}, processes ended: {len(kinds)}")
        for _, field, code in kinds:
            mine = [p for p in page if p["numbers"]["exit"] == code and {k: v for k, v in p["numbers"].items() if k in MARKS} == ({field: 1} if field else {})]
            check(f"one child line of page with exit {code} ({code:#x}), {f'{field} 1 and no other mark' if field else 'none of ' + ', '.join(MARKS)}, and opens {code >= 0xC0000000}", len(mine) == 1 and mine[0]["opens"] is (code >= 0xC0000000))
        check("no fault of the window", not faults_of(told))
    check(f"the end line says {cause(told)}", cause(told) == "closed")


def no_runtime(name: str, command, tree, base: bool, normal: dict[str, int], late: bool = False, unheard: bool = False) -> None:
    """Late, the runtime is there, but its data folder cannot be made: a file has its name. Unheard, the known limit: the failure comes before the window asks to hear it."""
    empty = tempfile.mkdtemp(prefix="empty-", dir=os.environ["RUNNER_TEMP"])
    how = "whose data folder cannot be made" if late else "with no runtime in WEBVIEW2_BROWSER_EXECUTABLE_FOLDER"
    app = App(f"{name}: a WebView2 {how}", command, tree, {} if late else {"WEBVIEW2_BROWSER_EXECUTABLE_FOLDER": empty}, taken="janela" if late else None)
    heard = until(80, lambda: "initialization failed" in app.err())
    say(f"pywebview heard the failure: {heard}, {time.monotonic() - app.shown:.1f} s after the window opened")
    time.sleep(3)
    shape = app.shape()
    say("the window:", shape, "and with a WebView2 that starts:", normal)
    barred = shape["page_under_top"] - normal["page_under_top"] >= shape["caption"] - 2 and shape["maximized"] == normal["maximized"]
    if unheard:
        check("the known limit: the window has no title bar", not barred)
    else:
        check("the window has its title bar, and the one of a WebView2 that starts has none", barred)
    app.x()
    told = app.show()
    faults = faults_of(told)
    if base or unheard:
        check("no fault", not faults)
    else:
        check(f"one fault, in window.started: {[(f['where'], f['fault']['type'], f['opens']) for f in faults]}", len(faults) == 1 and faults[0]["where"] == "window.started" and faults[0]["fault"]["type"] != "AttributeError")
    print("  run.err, what pywebview wrote:")
    for line in app.err().splitlines():
        if "WebView2" in line or "Exception" in line or "proof:" in line:
            print(f"    {line[:300]}")


def normal_shape(name: str, command, tree) -> dict[str, int]:
    app = App(f"{name}: the window of a WebView2 that starts", command, tree)
    app.page()
    shape = app.shape()
    say("the window:", shape)
    app.x()
    told = app.show()
    usual.update(each["where"] for each in told if each["kind"] == "fault")
    say("places that fail in the ordinary run of this machine:", sorted(usual))
    check("an ordinary run has no fault of the window and no child line of page", not any(each.startswith("window") for each in usual) and not children(told))
    return shape


def closed_while_it_starts(name: str, command, tree, told_as_fault: bool = False, after: float = 0.0) -> None:
    """Closed as soon as the window shows, before the page can start, or some time after it."""
    app = App(f"{name}: closed {after * 1000:.0f} ms after the window shows", command, tree, at_once=True)
    time.sleep(after)
    app.x()
    told = app.show()
    err = app.err()
    faults = [(f["where"], f["fault"]["type"], f["opens"]) for f in faults_of(told)]
    say("faults of the window:", faults)
    for line in err.splitlines():
        if "proof:" in line or "WebView2" in line or "0x8" in line or "Exception" in line:
            print(f"    {line[:300]}")
    if after:
        heard = "E_ABORT" if "E_ABORT" in err else "another failure" if "initialization failed" in err else "started or nothing"
        say(f"pywebview heard: {heard}")
    else:
        check("the close came while WebView2 started: pywebview heard E_ABORT", "E_ABORT" in err)
    if told_as_fault:
        check(f"the fault is back: {faults}", faults == [("window.started", "COMException", True)])
    else:
        check(f"no fault: {faults}", not faults)
    check(f"the end line says {cause(told)}", cause(told) == "closed")


PLANTED = "planted in started, with a private word"


def planted(name: str, command, tree, guarded: bool) -> None:
    app = App(name, command, tree)
    time.sleep(8)
    check("the app stays open", app.opened.poll() is None and answers())
    app.x()
    told = app.show()
    faults = faults_of(told)
    err = app.err()
    print("  run.err:")
    for line in err.splitlines():
        print(f"    {line[:300]}")
    if guarded:
        last = [(f["where"], f["fault"]["type"], f["opens"], f["fault"]["frames"][-1]["file"], f["fault"]["frames"][-1]["function"]) for f in faults]
        check(f"one fault, with opens true and the planted function last: {last}", last == [("window.started", "RuntimeError", True, "ports/window/run.py", "planted")])
        check("nothing of it in run.err", PLANTED not in err and "RuntimeError" not in err and "planted" not in err)
        check("its text is not in the journal", PLANTED not in json.dumps(told))
    else:
        check("no fault", not faults)
        check("the text of the error in run.err", PLANTED in err)


def run(item: str, what, *given, **named):
    """One item that breaks does not stop the next ones."""
    before = len(wrong)
    made = None
    try:
        made = what(*given, **named)
    except Exception:
        traceback.print_exc()
        sys.stderr.flush()
        wrong.append(f"{item} broke")
        for hwnd, pid in titled():
            say(f"ending what this proof opened: {hwnd:#x} of {pid}")
            kill(pid, 1)
        until(20, lambda: not titled() and not answers())
    say(f"RESULT {item}: {'PASS' if len(wrong) == before else 'FAIL'}")
    return made


def finish() -> None:
    faulthandler.cancel_dump_traceback_later()
    print("\n".join(["", "WRONG:", *wrong] if wrong else ["", "ALL OK"]), flush=True)
    sys.exit(1 if wrong else 0)
