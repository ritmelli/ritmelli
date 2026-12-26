"""Throwaway proof. Opens the app on a draft data folder, does to its window what Windows, a crash or a person does, and reads the journal it leaves."""

import asyncio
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
from statistics import median

SITE = "http://127.0.0.1:8799"
WM_CLOSE, WM_QUERYENDSESSION, WM_ENDSESSION = 0x10, 0x11, 0x16
WM_NCHITTEST, WM_SYSCOMMAND, SC_CLOSE = 0x84, 0x112, 0xF060
LOGOFF = 0x80000000
PORT = 9333
STUCK_S = 400
NATIVE = (("gpu-process", "gpu", 1), ("renderer", "renderer", 0xC0000005))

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
    def __init__(self, name: str, command: list[str], tree: Path | None, more: dict[str, str] | None = None, taken: str | None = None, at_once: bool = False, place: dict | None = None) -> None:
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
        if place:
            (self.draft / "local" / "Ritmelli").mkdir(exist_ok=True)
            (self.draft / "local" / "Ritmelli" / "janela.json").write_text(json.dumps(place), "utf-8")
        if tree:
            env["PYTHONPATH"] = str(tree / "src")
        env |= more or {}
        if titled() or answers():
            raise RuntimeError("an app is already open")
        self.began, self.clock = time.time(), time.perf_counter()
        self.opened = subprocess.Popen(command, env=env, cwd=tree or Path(command[0]).parent, creationflags=subprocess.DETACHED_PROCESS)
        stop = time.monotonic() + 90
        while not (found := titled()) and time.monotonic() < stop:
            time.sleep(0.005 if at_once else 0.25)
        if not found:
            raise RuntimeError(f"no window in 90 s; exit {self.opened.poll()}\n{self.err()}")
        self.shown = time.time()
        [(self.hwnd, self.pid)] = found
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


def window_state() -> dict | None:
    """What the state of the app says of its window: the first state event of the page's own stream."""
    with contextlib.suppress(OSError), urllib.request.urlopen(f"{SITE}/api/events", timeout=5) as stream:
        name = ""
        for line in stream:
            text = line.decode("utf-8").rstrip()
            if text.startswith("event: "):
                name = text[7:]
            elif text.startswith("data: ") and name == "state":
                window = json.loads(text[6:])["state"]["window"]
                return {each: window[each] for each in ("chromeless", "maximized")}
    return None


def as_it_opens(name: str, command, tree, broken: bool = False) -> tuple[dict[str, int], dict | None]:
    """The window as Windows shows it first: no command goes to the app, since focus_window restores a maximized window."""
    more = {"WEBVIEW2_BROWSER_EXECUTABLE_FOLDER": tempfile.mkdtemp(prefix="empty-", dir=os.environ["RUNNER_TEMP"])} if broken else {}
    app = App(f"{name}, as it opens", command, tree, more, at_once=True)
    time.sleep(6)
    shape, state = app.shape(), window_state()
    say("SHAPE", name, shape, "the state says", state, "the screen is", (user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)))
    app.x()
    say("faults of the window:", [(f["where"], f["fault"]["type"]) for f in faults_of(app.journal())])
    return shape, state


SAVED = {"largura": 900, "altura": 600, "x": 60, "y": 60, "maximizada": True}


def kept_maximized(name: str, command, tree, saved: bool) -> None:
    """Item 1 with a window that should open maximized: as it opens, and what the app saves of it when it closes. Only the runtime is missing."""
    empty = tempfile.mkdtemp(prefix="empty-", dir=os.environ["RUNNER_TEMP"])
    app = App(f"{name}, {'saved maximized' if saved else 'the first start'}", command, tree, {"WEBVIEW2_BROWSER_EXECUTABLE_FOLDER": empty}, at_once=True, place=SAVED if saved else None)
    time.sleep(6)
    shape = app.shape()
    box = wintypes.RECT()
    user32.GetWindowRect(app.hwnd, ctypes.byref(box))
    app.x()
    file = app.draft / "local" / "Ritmelli" / "janela.json"
    say("KEPT", name, "saved maximized" if saved else "the first start", "| opens", shape, (box.left, box.top, box.right, box.bottom), "| saves", file.read_text("utf-8") if file.exists() else None, "| faults", [f["fault"]["type"] for f in faults_of(app.journal())])


def barred(shape: dict[str, int], normal: dict[str, int]) -> bool:
    return shape["page_under_top"] - normal["page_under_top"] >= shape["caption"] - 2 and shape["maximized"] == normal["maximized"]


def early_as_it_opens(head, base, before=lambda name: None, plant=None) -> dict[str, int]:
    """Item 1 again, with the window as it opens, and the state that the app keeps of it."""
    before("head")
    normal, state = as_it_opens("head, a WebView2 that starts", *head)
    check(f"with a WebView2 that starts there is no title bar and the state says so: {state}", state == {"chromeless": True, "maximized": bool(normal["maximized"])})
    before("base")
    check("the base opens the same", as_it_opens("base, a WebView2 that starts", *base) == (normal, state))
    before("head")
    shape, state = as_it_opens("item 1, head", *head, broken=True)
    check(f"item 1, head: the title bar is there, and the state says {state}", barred(shape, normal) and state == {"chromeless": False, "maximized": bool(shape["maximized"])})
    before("base")
    shape, state = as_it_opens("item 1, base", *base, broken=True)
    check(f"item 1, base: no title bar, and the state says {state}", not barred(shape, normal))
    if plant:
        shape, state = as_it_opens("item 5, the second call taken out", *plant, broken=True)
        check(f"item 5: no title bar, and the state says {state}", not barred(shape, normal))
    return normal


def left_open() -> list[str]:
    """The processes of the app that are there when none should be, each with what it was asked to do."""
    return [f"{p['ProcessId']} under {p['ParentProcessId']}: {(p['CommandLine'] or '?')[-120:]}" for p in processes().values() if p["Name"].lower() == "ritmelli.exe"]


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
    check("the other faults are only of the sound devices", set(others) <= {"devices_at_start", "open_devices", "asyncio"} | usual)
    return [each for each in told if each["kind"] == "fault" and each["where"].startswith("window.")]


def children(told: list[dict]) -> list[dict]:
    return [each for each in told if each["kind"] == "child" and each["process"] == "page"]


def cause(told: list[dict]) -> str | None:
    ends = [each for each in told if each["kind"] == "end"]
    return ends[-1]["cause"] if ends else None


def killed(name: str, command, tree, base: bool, kinds=(("renderer", "renderer", 1),)) -> None:
    app = App(f"item 2, {name}: {', '.join(f'{k} ended with {c:#x}' for k, _, c in kinds)}", command, tree)
    for kind, _, code in kinds:
        there = app.page()
        mine = [p for p in there if kind_of(p) == kind]
        say("processes of the page:", [(p["ProcessId"], kind_of(p)) for p in there])
        done = [kill(p["ProcessId"], code) for p in mine]
        say(f"killed {len(done)} of type {kind}: {done}")
        check(f"there was a {kind} to kill", done and all(done))
        time.sleep(8)
    check("the app stays open", app.opened.poll() is None and answers() and titled())
    app.x()
    told = app.show()
    page = children(told)
    if base:
        check("no child line of page", not page)
    else:
        for _, field, code in kinds:
            mine = [p for p in page if p["numbers"].get(field) == 1]
            check(f"one child line of page with {field} 1, exit {code:#x} and opens {code >= 0xC0000000}", len(mine) == 1 and mine[0]["numbers"]["exit"] == code and mine[0]["opens"] is (code >= 0xC0000000))
    check(f"the end line says {cause(told)}", cause(told) == "closed")


def ended(name: str, command, tree, base: bool, lparam: int = 0) -> None:
    app = App(f"item 3, {name}: WM_QUERYENDSESSION and WM_ENDSESSION with 1, lParam {lparam:#x}", command, tree)
    app.page()
    say("WM_QUERYENDSESSION:", app.send(WM_QUERYENDSESSION, 0, lparam))
    say("WM_ENDSESSION with 1:", app.send(WM_ENDSESSION, 1, lparam))
    app.gone("WM_ENDSESSION with 1")
    told = app.show()
    if base:
        check(f"no line says session; the journal holds {cause(told)!r} in its place", not any("session" in json.dumps(each) for each in told))
    else:
        check(f"one end line, the last one, with the cause {cause(told)}", cause(told) == "session" and [each["kind"] for each in told].count("end") == 1 and told[-1]["kind"] == "end")


def cancelled(name: str, command, tree) -> None:
    app = App(f"item 4, {name}: WM_QUERYENDSESSION and WM_ENDSESSION with 0", command, tree)
    app.page()
    say("WM_QUERYENDSESSION:", app.send(WM_QUERYENDSESSION, 0))
    say("WM_ENDSESSION with 0:", app.send(WM_ENDSESSION, 0))
    time.sleep(10)
    check("10 s later the app is open, answers and shows its window", app.opened.poll() is None and answers() and titled() == [(app.hwnd, app.pid)])
    check("the journal has no end line", app.journal() and cause(app.show()) is None)
    app.x()
    say(f"then closed by the X: the end line says {cause(app.journal())}")


async def clicked(selector: str, escapes: int = 0) -> str:
    """A click of the mouse in the middle of an element of the page, through the debugger of WebView2. First, Escape closes what the first start asks, a dialog at a time."""
    import aiohttp

    async with aiohttp.ClientSession() as session:
        async with session.get(f"http://127.0.0.1:{PORT}/json") as answer:
            pages = [each for each in await answer.json(content_type=None) if each["type"] == "page"]
        async with session.ws_connect(pages[0]["webSocketDebuggerUrl"]) as socket:
            count = 0

            async def ask(method: str, **params):
                nonlocal count
                count += 1
                await socket.send_json({"id": count, "method": method, "params": params})
                while True:
                    got = await socket.receive_json(timeout=10)
                    if got.get("id") == count:
                        return got

            for _ in range(escapes):
                asks = "(document.querySelector('dialog[open]') ?? {}).id ?? null"
                say("the dialog on the page:", (await ask("Runtime.evaluate", expression=asks, returnByValue=True))["result"]["result"].get("value"))
                for kind in ("keyDown", "keyUp"):
                    await ask("Input.dispatchKeyEvent", type=kind, key="Escape", code="Escape", windowsVirtualKeyCode=27)
                await asyncio.sleep(1.5)
            code = f"""(() => {{ const e = document.querySelector({json.dumps(selector)}); if (!e) return null;
              const r = e.getBoundingClientRect(), x = r.x + r.width / 2, y = r.y + r.height / 2;
              return {{ x, y, text: e.textContent.trim(), top: e.contains(document.elementFromPoint(x, y)) }}; }})()"""
            at = (await ask("Runtime.evaluate", expression=code, returnByValue=True))["result"]["result"].get("value")
            if not at or not at["top"]:
                return f"not there: {at}"
            for kind in ("mousePressed", "mouseReleased"):
                with contextlib.suppress(Exception):
                    await ask("Input.dispatchMouseEvent", type=kind, x=at["x"], y=at["y"], button="left", clickCount=1)
            return f"clicked {at['text']!r} at {at['x']:.0f}, {at['y']:.0f}"


def by_the_x(name: str, command, tree) -> None:
    app = App(f"{name}: the X of Windows", command, tree)
    app.page()
    app.x()
    told = app.show()
    check(f"one end line, the last one, and it says {cause(told)}, not session", cause(told) == "closed" and [each["kind"] for each in told].count("end") == 1 and told[-1]["kind"] == "end")


def by_the_x_of_the_page(name: str, command, tree) -> None:
    app = App(f"item 5, {name}: the X that the page draws, and Shut down in its dialog", command, tree)
    app.page()
    first = asyncio.run(clicked("#window .close", escapes=3))
    say("the X:", first)
    time.sleep(2)
    second = asyncio.run(clicked("dialog[open] .yes"))
    say("the dialog:", second)
    check("both were clicked", first.startswith("clicked") and second.startswith("clicked"))
    if not second.startswith("clicked"):
        app.x()
        return
    app.gone("the X of the page")
    told = app.show()
    check(f"the end line says {cause(told)}, not session", cause(told) == "closed")


def no_runtime(name: str, command, tree, base: bool, normal: dict[str, int], late: bool = False, unheard: bool = False) -> None:
    """Late, the runtime is there, but its data folder cannot be made: a file has its name. Unheard, the known limit: the failure comes before the window asks to hear it."""
    empty = tempfile.mkdtemp(prefix="empty-", dir=os.environ["RUNNER_TEMP"])
    how = "whose data folder cannot be made" if late else "with no runtime in WEBVIEW2_BROWSER_EXECUTABLE_FOLDER"
    app = App(f"item 7, {name}: a WebView2 {how}", command, tree, {} if late else {"WEBVIEW2_BROWSER_EXECUTABLE_FOLDER": empty}, taken="janela" if late else None)
    heard = until(80, lambda: "initialization failed" in app.err())
    say("pywebview heard the failure:", heard)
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
    say("times pywebview wrote the failure in run.err:", app.err().count("initialization failed"))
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
    app = App(f"item 6, {name}", command, tree)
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
        last = [(f["where"], f["fault"]["type"], f["fault"]["frames"][-1]["file"], f["fault"]["frames"][-1]["function"]) for f in faults]
        check(f"one fault, with the planted function last: {last}", last == [("window.started", "RuntimeError", "ports/window/run.py", "planted")])
        check("nothing of it in run.err", PLANTED not in err and "RuntimeError" not in err and "planted" not in err)
        check("its text is not in the journal", PLANTED not in json.dumps(told))
    else:
        check("no fault", not faults)
        check("the text of the error in run.err", PLANTED in err)


def where_it_goes(marks: dict) -> str:
    """What the thread of the journal did from the return of diagnostics.ended to the end line written."""
    since, until_ = marks["returned"], marks["written"]

    def within(spans: list[list[float]]) -> list[float]:
        return [1000 * (min(end, until_) - max(begin, since)) for begin, end in spans if end > since and begin < until_]

    writes, touches = within(marks["writes"]), within(marks["touches"])
    rest = 1000 * (until_ - since) - sum(writes) - sum(touches)
    return f"{len(writes)} writes took {sum(writes):.2f} ms, the longest {max(writes, default=0):.2f}, {sum(each >= 1 for each in writes)} of 1 ms or more; utime {sum(touches):.2f} ms; between them {rest:.2f} ms"


def timed(name: str, command, tree: Path, burst: int, times: int, plant: bool = False) -> None:
    """From the return of diagnostics.ended to the end line written, as the thread of the journal sees it. Nothing else reads the file while the app closes."""
    took = []
    for turn in range(times):
        app = App(f"{name}, the time to the disk, {burst} records right before, close {turn + 1} of {times}", command, tree, {"PROOF_BURST": str(burst)})
        app.page()
        query = app.send(WM_QUERYENDSESSION, 0)
        end = app.send(WM_ENDSESSION, 1)
        answered = time.perf_counter()
        app.gone("WM_ENDSESSION with 1")
        marks = json.loads((app.draft / "marks.json").read_text("utf-8"))
        told = app.journal()
        inside, window = (1000 * (each - marks["returned"]) for each in (marks["written"], answered))
        took.append((inside, window))
        say(f"line written {inside:.2f} ms after the return; the window answered WM_ENDSESSION {window:.2f} ms after it; {query} {end}")
        say(where_it_goes(marks))
        bursts = sum(each.get("code") == "proof.burst" for each in told)
        say(f"the end line: cause {cause(told)}, lost {told[-1].get('lost')}, after {bursts} records")
        check("the last line is the end of the session", cause(told) == "session" and told[-1]["kind"] == "end")
        if not plant:
            check("no record is lost", told[-1]["lost"] == 0 and bursts == burst)
        if plant:
            say("under 100 ms" if inside < 100 else "100 ms or over")
        else:
            check("under 100 ms", inside < 100)
    inside, window = zip(*took, strict=True)
    say(f"SUMMARY {burst} records before, {times} closes: {sum(each >= 100 for each in inside)} at 100 ms or over; written {', '.join(f'{each:.1f}' for each in inside)} ms after the return; the window answered {', '.join(f'{each:.1f}' for each in window)} ms after it; median written {median(inside):.1f}; after the answer in {sum(a > b for a, b in took)}")
    return took


def slower(plain: list[tuple[float, float]], paused: list[tuple[float, float]]) -> None:
    """The bar of the plant with the pause back: the median over twice as long, and the line after the window's answer in most closes."""
    a, b = (median(inside for inside, _ in took) for took in (plain, paused))
    late = sum(inside > window for inside, window in paused)
    say(f"median {a:.1f} ms with no pause, {b:.1f} ms with the pause back, {b / a:.2f} times; the line after the answer in {late} of {len(paused)}; 100 ms or over in {sum(inside >= 100 for inside, _ in paused)}")
    check("the median is over twice as long", b > 2 * a)
    check("the line comes after the window's answer in most closes", 2 * late > len(paused))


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
