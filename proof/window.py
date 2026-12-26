"""The window of Ritmelli with a WebView2 that fails, on a Windows with no Ritmelli open. From the root of a clone, as an administrator:

    uv run python proof/window.py source <the head> <the base>
    python proof/window.py early|late <the ritmelli.exe of the head, installed> <a ritmelli.exe of the base>

Each run opens the app on a data folder of its own and sends it no command. Item 2 opens the debugger of WebView2 by a policy, which leaves at its end."""

import asyncio
import contextlib
import ctypes
import faulthandler
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.request
import winreg
from ctypes import wintypes
from pathlib import Path
from statistics import median, quantiles

TEMP = Path(os.environ.get("RUNNER_TEMP") or tempfile.gettempdir())
SITE, DEBUGGER = "http://127.0.0.1:8799", 9333
POLICY = r"SOFTWARE\Policies\Microsoft\Edge\WebView2\AdditionalBrowserArguments"
PORT = "src/ritmelli/ports/window/run.py"
CALL, RESTORE = b"        webview2.EnsureCoreWebView2Async(None)\n", b"        _restore(window, bounds, asked)\n"
NO_CARD = {"devices_at_start", "open_devices", "asyncio"}
NO_FILES = [("window.started", "WebView2RuntimeNotFoundException", ["FileNotFoundException"], True)]
NO_FOLDER = [("window.started", "COMException", [], True)]
FAILED = "initialization failed"
PLACE = {"largura": 900, "altura": 600, "x": 60, "y": 60}
MAXIMIZED, NORMAL = PLACE | {"maximizada": True}, PLACE | {"maximizada": False}
CASES = {
    "a first start": {},
    "saved maximized": {"janela.json": MAXIMIZED},
    "saved at a place": {"janela.json": NORMAL},
    "saved at a place, in pixels too": {"janela.json": NORMAL, "physical/janela.json": PLACE},
}
WM_NCHITTEST, WM_SYSCOMMAND, SC_CLOSE, SM_CYCAPTION, HTCAPTION = 0x84, 0x112, 0xF060, 4, 2
HWND, UINT, WPARAM, LPARAM = wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t
user32 = ctypes.WinDLL("user32")
user32.SendMessageTimeoutW.argtypes = [HWND, UINT, WPARAM, LPARAM, UINT, UINT, ctypes.POINTER(ctypes.c_size_t)]
user32.PostMessageW.argtypes = [HWND, UINT, WPARAM, LPARAM]
wrong: list[str] = []
bare: dict[bool, int] = {}
lates: list[tuple[str, dict, float]] = []


def say(*what: object) -> None:
    print(time.strftime("%H:%M:%S", time.gmtime()), *what, flush=True)


def check(what: str, ok: object) -> None:
    say("  ok   " if ok else "  WRONG", what)
    if not ok:
        wrong.append(what)


def until(seconds: float, done, step: float = 0.25):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if got := done():
            return got
        time.sleep(step)
    return None


def windows() -> list[tuple[int, int]]:
    """The handle and the process of each visible window of the app."""
    found = []

    def one(hwnd, _):
        text, pid = ctypes.create_unicode_buffer(64), wintypes.DWORD()
        user32.GetWindowTextW(hwnd, text, 64)
        if text.value == "Ritmelli" and user32.IsWindowVisible(hwnd):
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            found.append((hwnd, pid.value))
        return True

    user32.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, HWND, LPARAM)(one), 0)
    return found


def state() -> dict | None:
    """What the app says of its window: the first state of the stream that its page reads. None when it does not answer."""
    with contextlib.suppress(OSError), urllib.request.urlopen(f"{SITE}/api/events", timeout=5) as stream:
        name = ""
        for line in stream:
            what, _, text = line.decode("utf-8").rstrip().partition(": ")
            if what == "data" and name == "state":
                window = json.loads(text)["state"]["window"]
                return {each: window[each] for each in ("chromeless", "maximized")}
            name = text if what == "event" else name
    return None


def processes(name: str, of: str) -> dict[int, str]:
    """The processes of this name with this in the command line."""
    asked = f"Get-CimInstance Win32_Process | Where-Object Name -eq '{name}' | Select-Object ProcessId,CommandLine | ConvertTo-Json -Compress"
    out = subprocess.run(["powershell", "-NoProfile", "-Command", asked], capture_output=True, encoding="utf-8", errors="replace", check=True).stdout.strip()
    found = json.loads(out) if out else []
    return {each["ProcessId"]: each["CommandLine"] or "" for each in (found if isinstance(found, list) else [found]) if of in (each["CommandLine"] or "")}


def end(pids) -> None:
    for pid in pids:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, check=False)


class App:
    """One run of the app, from its launch to its close."""

    def __init__(self, name: str, given, saved: dict | None = None, broken: bool = False, late: bool = False) -> None:
        say("----", name)
        faulthandler.dump_traceback_later(300, exit=True, file=sys.stdout)
        if windows() or state():
            raise RuntimeError("an app is already open")
        command, tree = given
        draft = Path(tempfile.mkdtemp(prefix="proof-", dir=TEMP))
        self.data = draft / "local" / "Ritmelli"
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        env |= {"LOCALAPPDATA": str(draft / "local"), "XDG_CACHE_HOME": str(draft / "cache")}
        for folder in (self.data, draft / "cache", draft / "empty"):
            folder.mkdir(parents=True)
        if tree:
            env["PYTHONPATH"] = str(tree / "src")
        if broken:
            env["WEBVIEW2_BROWSER_EXECUTABLE_FOLDER"] = str(draft / "empty")
        if late:
            (self.data / "janela").write_text("a file")
        for file, place in (saved or {}).items():
            (self.data / file).parent.mkdir(exist_ok=True)
            (self.data / file).write_text(json.dumps(place), "utf-8")
        self.began = time.time()
        self.opened = subprocess.Popen(command, env=env, cwd=tree or Path(command[0]).parent, creationflags=subprocess.DETACHED_PROCESS)
        found = until(90, windows, 0.005)
        self.shown = time.time()
        if not found:
            raise RuntimeError(f"no window in 90 s; exit {self.opened.poll()}\n{self.err()}")
        [(self.hwnd, _)] = found

    def err(self) -> str:
        with contextlib.suppress(OSError):
            return (self.data / "logs" / "run.err").read_text("utf-8", "replace")
        return ""

    def shape(self) -> dict:
        """How far the page starts under the top of the window, what Windows says is 18 px under that top, 2 for a title bar, and where the window is."""
        box, page, hit = wintypes.RECT(), wintypes.POINT(0, 0), ctypes.c_size_t(0)
        user32.GetWindowRect(self.hwnd, ctypes.byref(box))
        user32.ClientToScreen(self.hwnd, ctypes.byref(page))
        user32.SendMessageTimeoutW(self.hwnd, WM_NCHITTEST, 0, (box.top + 18) << 16 | (box.left + 200) & 0xFFFF, 0, 30000, ctypes.byref(hit))
        return {"maximized": bool(user32.IsZoomed(self.hwnd)), "page": page.y - box.top, "hit": hit.value, "box": [box.left, box.top, box.right, box.bottom]}

    def close(self) -> list[tuple]:
        """Closes the window by its X and gives the faults of the window in the journal."""
        user32.PostMessageW(self.hwnd, WM_SYSCOMMAND, SC_CLOSE, 0)
        code = self.opened.wait(60)
        until(20, lambda: not windows() and not state())
        told = [json.loads(line) for line in (self.data / "logs" / "diagnostics.jsonl").read_text("utf-8").splitlines()]
        faults = [(f["where"], f["fault"]["type"], [c["type"] for c in f["fault"]["causes"]], f["opens"]) for f in told if f["kind"] == "fault"]
        others = {where for where, *_ in faults if not where.startswith("window.")}
        ends = [each["cause"] for each in told if each["kind"] == "end"]
        check(f"exit {code}, the journal ends with {ends}, and has faults in {sorted(others)}", code == 0 and ends == ["closed"] and others <= NO_CARD)
        return [each for each in faults if each[0].startswith("window.")]


def barred(shape: dict) -> bool:
    """Whether the title bar is there, against a window in the same state, maximized or not, of a WebView2 that starts."""
    return shape["page"] - bare[shape["maximized"]] >= user32.GetSystemMetrics(SM_CYCAPTION) - 2 and shape["hit"] == HTCAPTION


def opens(name: str, given, case: str, broken: bool = True) -> tuple[dict, dict, list, int]:
    app = App(f"{name}, {case}, {'no files of WebView2' if broken else 'a WebView2 that starts'}", given, CASES[case], broken=broken)
    time.sleep(6)
    shape, says = app.shape(), state()
    faults = app.close()
    kept = {file: json.loads((app.data / file).read_text("utf-8")) for file in ("janela.json", "physical/janela.json") if (app.data / file).exists()}
    heard = app.err().count(FAILED)
    say("SEEN", json.dumps({"who": name, "case": case, "broken": broken, **shape, "state": says, "saves": kept, "faults": faults, "heard": heard}))
    return shape, kept, faults, heard


def started_window(case: str, apps: dict, use) -> None:
    """A WebView2 that starts. Its window has no title bar, and each one of a WebView2 that fails is told by it."""
    seen = []
    for name in ("base", "head"):
        use(name)
        seen.append(opens(name, apps[name], case, broken=False))
    bare[seen[0][0]["maximized"]] = seen[0][0]["page"]
    check(f"a WebView2 that starts, {case}: the head opens and saves the window as the base, with no title bar and no fault", seen[0] == seen[1] and not barred(seen[1][0]) and seen[1][2:] == ([], 0))


def failed_window(case: str, apps: dict, use, order: tuple[str, str]) -> None:
    """Items 1 and 7."""
    seen = {}
    for name in order:
        use(name)
        seen[name] = opens(name, apps[name], case)
    (shape, kept, faults, heard), (was, saved, none, once) = seen["head"], seen["base"]
    place = CASES[case].get("janela.json", MAXIMIZED)
    check(f"item 1, head, {case}: the title bar and one fault", barred(shape) and faults == NO_FILES)
    check(f"item 1, base, {case}: no title bar and no fault", not barred(was) and none == [])
    check(f"pywebview wrote the failure {heard} times on the head and {once} on the base", (heard, once) == (2, 1))
    check(f"item 7, {case}: the head opens where the base does", shape["maximized"] is was["maximized"] is place["maximizada"] and shape["box"] == was["box"])
    check(f"item 7, {case}: the head saves what the base does", kept == saved and kept["janela.json"]["maximizada"] is place["maximizada"])
    if CASES[case]:
        check(f"item 7, {case}: what was saved stays", kept["janela.json"] == place)
    if not place["maximizada"]:
        check(f"item 7, {case}: the window is at its place", shape["box"] == [60, 60, 960, 660])


def as_it_opens(apps: dict, use, rounds: int) -> None:
    for case in ("a first start", "saved at a place"):
        run(started_window, case, apps, use)
    for turn in range(rounds):
        for case in CASES:
            run(failed_window, case, apps, use, ("head", "base") if turn % 2 else ("base", "head"))


async def _page() -> dict | None:
    import aiohttp

    asked = """(() => { const [n] = performance.getEntriesByType('navigation');
      return { href: location.href, origin: performance.timeOrigin, loaded: n ? n.loadEventEnd : 0 }; })()"""
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5, sock_connect=0.2)) as session:
        async with session.get(f"http://127.0.0.1:{DEBUGGER}/json") as answer:
            [page] = [each for each in await answer.json(content_type=None) if each["type"] == "page"]
        async with session.ws_connect(page["webSocketDebuggerUrl"]) as socket:
            await socket.send_json({"id": 1, "method": "Runtime.evaluate", "params": {"expression": asked, "returnByValue": True}})
            while (got := await socket.receive_json(timeout=5)).get("id") != 1:
                pass
    found = got["result"]["result"].get("value")
    return found if found and found["loaded"] and found["href"].startswith(SITE) else None


def page() -> dict | None:
    with contextlib.suppress(Exception):
        return asyncio.run(_page())
    return None


def starts(name: str, given, again: list[str]) -> float:
    """Item 2, one start: the ms from the launch to the end of the load, by the clock of the page."""
    app = App(f"item 2, {name}", given)
    first = until(40, page, 0.05)
    time.sleep(3)
    last, faults, err = page(), app.close(), app.err()
    check(f"no fault of the window: {faults}", faults == [])
    if last["origin"] != first["origin"]:
        again.append(name)
    if given[1]:
        heard = [err.count(f"proof: {each}\n") for each in ("WebView2 started", "WebView2 failed", "a load began", "a load ended")]
        check(f"pywebview hears one start, and the page starts to load and loads once: {heard}", heard == [1, 0, 1, 1])
    took = last["origin"] + last["loaded"] - app.began * 1000
    say(f"loaded {took:.1f} ms after the launch")
    return took


def paired(apps: dict, use, pairs: int) -> None:
    """Item 2. The order changes at each pair, and the first start of the machine does not count."""
    took, again = {"head": [], "base": []}, []
    with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, POLICY, 0, winreg.KEY_WRITE) as key:
        for name in ("ritmelli.exe", "pythonw.exe", "*"):
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, f"--remote-debugging-port={DEBUGGER}")
    try:
        use("base")
        run(starts, "base, not counted", apps["base"], [])
        for turn in range(pairs):
            for name in ("base", "head")[:: -1 if turn % 2 else 1]:
                use(name)
                if ms := run(starts, f"{name}, {turn + 1} of {pairs}", apps[name], again):
                    took[name].append(ms)
    finally:
        winreg.DeleteKey(winreg.HKEY_LOCAL_MACHINE, POLICY)
    low, _, high = quantiles(took["base"], n=4)
    apart = median(took["head"]) - median(took["base"])
    for name, each in took.items():
        say(f"SUMMARY item 2, {name}, {len(each)} starts: median {median(each):.1f} ms; {', '.join(f'{ms:.0f}' for ms in each)}")
    say("SUMMARY item 2, starts where the page was seen loading a second time:", again)
    check(f"item 2: {len(took['head'])} and {len(took['base'])} starts, head minus base {apart:+.1f} ms, the middle half of the base {high - low:.1f} ms wide", len(took["head"]) == len(took["base"]) == pairs and abs(apart) < high - low)


def late(name: str, given) -> None:
    """Item 3. The data folder of WebView2 cannot be made, since a file has its name."""
    app = App(f"item 3, {name}", given, late=True)
    heard = until(100, lambda: FAILED in app.err() and time.time() - app.shown)
    time.sleep(2)
    shape, faults, times = app.shape(), app.close(), app.err().count(FAILED)
    lates.append((name, shape, heard))
    check(f"item 3, {name}: told {heard and round(heard, 1)} s after the window, pywebview heard it {times} time, faults {faults}", heard and times == 1 and faults == NO_FOLDER)


def lates_checked(count: int) -> None:
    say("SUMMARY item 3, in the order they ran:", [(name, heard and round(heard, 1)) for name, _, heard in lates])
    check(f"item 3: {len(lates)} of {count} runs, each with its title bar: {[shape for _, shape, _ in lates][:1]}", len(lates) == count and all(barred(shape) for _, shape, _ in lates))


def left_ended() -> None:
    left = processes("msedgewebview2.exe", "proof-")
    say("ending the processes of WebView2 left:", list(left))
    end(left)
    time.sleep(2)


def closed_while_it_starts(name: str, given) -> None:
    app = App(f"item 4, {name}", given)
    faults, err = app.close(), app.err()
    check(f"item 4, {name}: pywebview heard E_ABORT, faults of the window {faults}", "E_ABORT" in err and faults == [])


def run(what, *given):
    """One run that breaks does not stop the next ones."""
    try:
        return what(*given)
    except Exception:
        traceback.print_exc(file=sys.stdout)
        check(f"{what.__name__} broke, {given[:1]}", False)
        end(pid for _, pid in windows())
        until(20, lambda: not windows() and not state())
    return None


def from_the_source(head: str, base: str) -> None:
    command = [str(Path(sys.executable).with_name("pythonw.exe")), str(Path(__file__).resolve()), "app"]

    def git(*what: str, cwd: Path | None = None) -> str:
        return subprocess.run(["git", *what], cwd=cwd, check=True, capture_output=True, encoding="utf-8").stdout.strip()

    def tree(name: str, commit: str, instead: bytes | None = None) -> tuple[list[str], Path]:
        where = Path(tempfile.mkdtemp(prefix="tree-", dir=TEMP)) / name
        git("worktree", "add", "--detach", str(where), commit)
        if instead is not None:
            text = (where / PORT).read_bytes().replace(b"\r\n", b"\n")
            assert text.count(CALL + RESTORE) == 1
            (where / PORT).write_bytes(text.replace(CALL + RESTORE, instead))
        say("TREE", name, git("rev-parse", "HEAD", cwd=where), git("diff", "--ignore-space-at-eol", "-U1", cwd=where) or "with no change")
        return command, where

    git("fetch", "-q", "--depth=1", "origin", head, base)
    apps = {"head": tree("head", head), "base": tree("base", base)}
    without, after = tree("without", head, RESTORE), tree("after", head, RESTORE + CALL)
    as_it_opens(apps, lambda name: None, 2)

    def planted() -> None:
        for case in ("a first start", "saved at a place"):
            shape, _, faults, _ = opens("no second call", without, case)
            check(f"item 5, no second call, {case}: no title bar and no fault, so item 1 fails", not barred(shape) and faults == [])
        for case in ("a first start", "saved maximized"):
            shape, kept, faults, _ = opens("the second call after _restore", after, case)
            check(f"item 5, the second call after _restore, {case}: not maximized, and saved so, so item 7 fails", not shape["maximized"] and kept["janela.json"]["maximizada"] is False)
            check("item 1 still passes with it", barred(shape) and faults == NO_FILES)

    run(planted)
    run(paired, apps, lambda name: None, 20)
    for turn in range(5):
        run(closed_while_it_starts, f"head, {turn + 1} of 5", apps["head"])
    for order in [("base", "head")] * 3 + [("head", "base")] * 3:
        for name in order:
            run(late, f"{name}, {order[0]} first", apps[name])
    for name in ("head", "base"):
        left_ended()
        run(late, f"{name}, with nothing left open", apps[name])
    left_ended()
    lates_checked(14)


def installed(what: str, exe: Path, other: Path) -> None:
    kept = Path(tempfile.mkdtemp(prefix="exes-", dir=TEMP))
    held = {"head": Path(shutil.copy(exe, kept / "head.exe")), "base": Path(shutil.copy(other, kept / "base.exe"))}
    apps = dict.fromkeys(held, ([str(exe)], None))

    def use(name: str) -> None:
        for turn in range(80):
            try:
                shutil.copyfile(held[name], exe)
                return
            except PermissionError:
                if turn == 40:
                    left = processes(exe.name, "")
                    say("LEFT OPEN 10 s after its window closed:", left)
                    end(left)
                time.sleep(0.25)
        raise RuntimeError("the exe is still open")

    if what == "late":
        for order in [("head", "base")] * 3 + [("base", "head")] * 3:
            for name in order:
                use(name)
                run(late, f"{name}, {order[0]} first", apps[name])
        left_ended()
    as_it_opens(apps, use, 1)
    if what == "late":
        lates_checked(12)
        return
    run(paired, apps, use, 10)
    use("head")
    for turn in range(5):
        run(closed_while_it_starts, f"head, {turn + 1} of 5", apps["head"])


def opened_and_heard() -> None:
    """The app of the tree in PYTHONPATH, with no change. It also writes in run.err what pywebview hears of WebView2."""
    import webview

    from ritmelli import app

    start = webview.start

    def tells(owner: type, name: str, what) -> None:
        real = getattr(owner, name)

        def told(self, sender, args):
            print(f"proof: {what(args)}", file=sys.stderr)
            return real(self, sender, args)

        setattr(owner, name, told)

    def starting(**given):
        from webview.platforms.edgechromium import EdgeChrome

        tells(EdgeChrome, "on_webview_ready", lambda args: f"WebView2 {'started' if args.IsSuccess else 'failed'}")
        tells(EdgeChrome, "on_navigation_start", lambda args: "a load began")
        tells(EdgeChrome, "on_navigation_completed", lambda args: "a load ended")
        start(**given)

    webview.start = starting
    sys.argv[1:] = []
    sys.exit(app.main([]))


if __name__ == "__main__":
    what, *given = sys.argv[1:]
    if what == "app":
        opened_and_heard()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    say("the screen:", [user32.GetSystemMetrics(each) for each in (0, 1)])
    if what == "source":
        from_the_source(*given)
    else:
        installed(what, *map(Path, given))
    faulthandler.cancel_dump_traceback_later()
    print("\n".join(["WRONG:", *wrong] if wrong else ["ALL OK"]), flush=True)
    sys.exit(1 if wrong else 0)
