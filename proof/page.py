"""Throwaway proof. Opens the installed app on a draft data folder, with the usage choice off, breaks a file of its page in some runs, and reads the journal it leaves."""

import asyncio
import contextlib
import ctypes
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import winreg
from ctypes import wintypes
from pathlib import Path
from urllib.parse import quote

SITE = "http://127.0.0.1:8799"
PORT = 9333
POLICY = r"SOFTWARE\Policies\Microsoft\Edge\WebView2\AdditionalBrowserArguments"
RUNTIME = r"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
WM_SYSCOMMAND, SC_CLOSE = 0x112, 0xF060
REFRACTION, DEVICES = "pieces/refraction.js", "pieces/devices/piece.js"
WHOLE = "  const image = pen.createImageData(w, h);"
ZERO = "  const image = pen.createImageData(0, h);"
DRAW = "  function draw() {"
TITLE = "Nome Secreto"
SECRETS = (
    TITLE, "busca secreta", "https://youtu.be/dQw4w9WgXcQ", "dQw4w9WgXcQ", "Microfone Secreto (USB)", "fulano",
    r"C:\Users\fulano\Music\Nome Secreto.m4a", "tok_segredo", "pair=123456", "192.168.0.7", "Song Title", "/x.js",
)  # fmt: skip
SOWN = (
    "const U = new URL('src/x.js', location.href).href, W = " + json.dumps(SECRETS[:10]) + ";"
    " const M = ['Song Title', ...W.flatMap((s) => [`${s} ${U}:10:20`, `    at ${s} (${U}:10:20)`, `${s}@${U}:10:20`, `${U}?${s}:10:20`])].join('\\n');"
    " const real = navigator.sendBeacon.bind(navigator); navigator.sendBeacon = (to, body) => { (globalThis.sent ??= []).push(body); return real(to, body); };"
)
ASK = """(() => { const [n] = performance.getEntriesByType('navigation'); let native;
  try { document.createElement('canvas').getContext('2d').createImageData(0, 1); } catch (e) { native = [e.name, e instanceof Error, e.stack]; }
  return { ready: document.body.dataset.ready, role: document.body.dataset.role, sight: document.visibilityState, seconds: performance.now() / 1000, load: n.type,
    size: [innerWidth, innerHeight], glasses: document.querySelectorAll('.refraction').length, maps: [...document.querySelectorAll('feImage')].filter((e) => e.getAttribute('href')).length,
    dialog: document.querySelector('dialog[open]')?.id ?? null, webview: 'webview' in (window.chrome ?? {}), agent: navigator.userAgent, native, sent: globalThis.sent ?? null }; })()"""
DEAF = "document.head.append(Object.assign(document.createElement('link'), { rel: 'stylesheet', href: 'src/none.css' })) ?? 1"

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
EACH = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
exe = Path(sys.argv[1])
src = exe.parent / "_internal" / "ui" / "src"
wrong: list[str] = []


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
        time.sleep(0.2)
    return None


def window() -> int:
    found = []

    def one(hwnd, _):
        text = ctypes.create_unicode_buffer(64)
        user32.GetWindowTextW(hwnd, text, 64)
        if text.value == "Ritmelli" and user32.IsWindowVisible(hwnd):
            found.append(hwnd)
        return True

    user32.EnumWindows(EACH(one), 0)
    return found[0] if found else 0


def post(name: str, **args: object) -> int:
    asked = urllib.request.Request(f"{SITE}/api/command/{name}", json.dumps(args).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(asked, timeout=5) as answer:
            return answer.status
    except urllib.error.HTTPError as error:
        return error.code
    except OSError:
        return 0


def state() -> dict:
    name = ""
    with urllib.request.urlopen(f"{SITE}/api/events", timeout=5) as stream:
        for line in stream:
            text = line.decode("utf-8").rstrip()
            if text.startswith("event: "):
                name = text[7:]
            elif text.startswith("data: ") and name == "state":
                return json.loads(text[6:])["state"]
    return {}


def page_there() -> str:
    """The process other than this one that holds a connection to the app: the network one of WebView2."""
    out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, check=False).stdout
    rows = [line.split() for line in out.splitlines() if "ESTABLISHED" in line]
    pids = {row[4] for row in rows if row[2] == "127.0.0.1:8799" and row[4] != str(os.getpid())}
    for pid in pids:
        named = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True, text=True, check=False).stdout
        if "msedgewebview2" in named.lower():
            return pid
    return ""


async def _asked(code: str, shot: bool) -> object:
    import aiohttp

    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as session:
        async with session.get(f"http://127.0.0.1:{PORT}/json") as answer:
            [page] = [each for each in await answer.json(content_type=None) if each["type"] == "page"]
        async with session.ws_connect(page["webSocketDebuggerUrl"], max_msg_size=0) as socket:

            async def ask(number: int, method: str, **params):
                await socket.send_json({"id": number, "method": method, "params": params})
                while (got := await socket.receive_json(timeout=15)).get("id") != number:
                    pass
                return got["result"]

            if shot:
                size = {"x": 0, "y": 0, "width": 1334, "height": 797, "scale": 0.5}
                got = await ask(1, "Page.captureScreenshot", format="webp", quality=40, clip=size)
                print("SHOT", got["data"], flush=True)
            return (await ask(2, "Runtime.evaluate", expression=code, returnByValue=True))["result"].get("value")


def ask(code: str, shot: bool = False) -> object:
    return asyncio.run(_asked(code, shot))


@contextlib.contextmanager
def debugged():
    """The policy of the machine that opens the port of the debugger of WebView2. The key goes at the end."""
    with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, POLICY, 0, winreg.KEY_WRITE) as key:
        winreg.SetValueEx(key, "ritmelli.exe", 0, winreg.REG_SZ, f"--remote-debugging-port={PORT}")
    try:
        yield
    finally:
        winreg.DeleteKey(winreg.HKEY_LOCAL_MACHINE, POLICY)


@contextlib.contextmanager
def planted(file: str, old: str, new: str):
    """A plant in the page of the installed app, on one line. The file goes back at the end."""
    path = src / file
    before = path.read_bytes()
    lines = before.decode("utf-8").split("\n")
    [at] = [n for n, line in enumerate(lines) if line.rstrip("\r") == old]
    lines[at] = lines[at].replace(old, new)
    path.write_bytes("\n".join(lines).encode("utf-8"))
    say(f"the plant, {file}:{at + 1}: {new.strip()[:200]}")
    try:
        yield at + 1
    finally:
        path.write_bytes(before)


class App:
    def __init__(self, name: str) -> None:
        say(f"---- {name}")
        if window() or post("focus_window"):
            raise RuntimeError("an app is already open")
        self.draft = Path(tempfile.mkdtemp(prefix="draft-", dir=os.environ["RUNNER_TEMP"]))
        self.data = self.draft / "local" / "Ritmelli"
        (self.data / "library").mkdir(parents=True)
        (self.draft / "cache").mkdir()
        chosen = {"version": 1, "values": {"telemetry.choice": "off", "telemetry.text_version": "2"}}
        (self.data / "library" / "settings.json").write_text(json.dumps(chosen), "utf-8")
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        env |= {"LOCALAPPDATA": str(self.draft / "local"), "XDG_CACHE_HOME": str(self.draft / "cache")}
        self.child = subprocess.Popen([str(exe)], env=env, cwd=exe.parent, creationflags=subprocess.DETACHED_PROCESS)
        if not until(90, window) or not until(60, lambda: post("focus_window") == 200):
            raise RuntimeError(f"no window; exit {self.child.poll()}")
        self.hwnd = window()

    def ready(self) -> None:
        pid = until(60, page_there)
        check(f"the WebView2 of the app, pid {pid}, is connected to it", pid)
        time.sleep(4)
        say("the choice the app has:", state().get("telemetry"))
        check("the usage choice is off", (state().get("telemetry") or {}).get("choice") == "off")

    def journal(self) -> list[dict]:
        with contextlib.suppress(OSError):
            return [json.loads(line) for line in (self.data / "logs" / "diagnostics.jsonl").read_text("utf-8").splitlines()]
        return []

    def screen(self) -> list[dict]:
        return [each for each in self.journal() if each.get("process") == "screen"]

    def close(self, how: str) -> None:
        began = time.monotonic()
        if how == "the X":
            user32.PostMessageW(self.hwnd, WM_SYSCOMMAND, SC_CLOSE, 0)
        else:
            post("shutdown")
        try:
            code = self.child.wait(60)
        except subprocess.TimeoutExpired:
            self.child.kill()
            check(f"the app closes by {how}", False)
            return
        check(f"the app closes by {how}: exit {code}, {time.monotonic() - began:.1f} s", code == 0)
        until(20, lambda: not window() and not post("focus_window"))
        told = self.journal()
        kinds = {}
        for each in told:
            what = f"{each['kind']} {each.get('process') or ''} {each.get('where') or each.get('code') or ''}".replace("  ", " ").strip()
            kinds[what] = kinds.get(what, 0) + 1
        say(f"the journal, {len(told)} lines:", kinds)
        end = told[-1] if told else {}
        check(f"the journal ends whole: {end.get('kind')} {end.get('cause')}, lost {end.get('lost')}", (end.get("kind"), end.get("cause"), end.get("lost")) == ("end", "closed", 0))

    def none(self, when: str) -> None:
        rows = self.screen()
        check(f"{len(rows)} records of the screen {when}", not rows)
        for each in rows:
            print(f"    {json.dumps(each)}")

    def one(self, kind: str, file: str, function: str, line: int) -> None:
        until(40, self.screen)
        time.sleep(10)
        rows = self.screen()
        for each in rows:
            print(f"    {json.dumps(each)}")
        check(f"one record of the screen: {len(rows)}", len(rows) == 1)
        if rows:
            fault, last = rows[0]["fault"], (rows[0]["fault"]["frames"] or [{}])[-1]
            check(f"its type is {fault['type']}", fault["type"] == kind)
            check(f"its last frame is {last}", (last.get("file"), last.get("function"), last.get("line")) == (file, function, line))
            check(f"where is {rows[0]['where']}, opens {rows[0]['opens']}", rows[0]["where"].startswith("pc.") and rows[0]["opens"] is True)

    def private(self) -> None:
        """No secret of the plant in a file of logs/, as text of one or of two bytes, as JSON and as an address write it."""
        files = [path for path in (self.data / "logs").rglob("*") if path.is_file()]
        held = {path.name: path.read_bytes() for path in files}
        say("logs/ holds:", {name: len(text) for name, text in held.items()})
        forms = {s: {s, json.dumps(s)[1:-1], quote(s), quote(s, safe=""), s.replace("\\", "/")} for s in SECRETS}
        found = [(s, name) for s, each in forms.items() for form in each for name, text in held.items() if form.encode() in text or form.encode("utf-16-le") in text]
        check(f"none of the {len(SECRETS)} texts of the plant in the {len(files)} files of logs/: {found}", not found)
        check("the same search finds the place of the record", DEVICES.encode() in held.get("diagnostics.jsonl", b""))

    def unnamed(self) -> None:
        text = (self.data / "logs" / "diagnostics.jsonl").read_text("utf-8").lower()
        given = (os.environ["USERNAME"], os.environ["COMPUTERNAME"], "127.0.0.1", "source width")
        found = [each for each in given if each.lower() in text]
        check(f"no name of the user or of the PC, no address and nothing of the message in the journal: {found}", not found)


def page_says(app: App, shot: bool = False) -> dict:
    said = ask(ASK, shot)
    for name, value in said.items():
        print(f"    page {name}: {json.dumps(value)}")
    check("the page is ready, in sight, and in WebView2", said["ready"] == "1" and said["sight"] == "visible" and said["webview"])
    return said


def healthy() -> None:
    check("the installed page has no plant", WHOLE in (src / REFRACTION).read_text("utf-8").splitlines())
    app = App("the healthy page, open for 60 s")
    app.ready()
    app.none("as the 60 s begin")
    time.sleep(60)
    check("the page is still connected", page_there())
    app.none("after 60 s more")
    app.close("the X")
    app.none("after it closed")
    with debugged():
        app = App("the healthy page again, open for 60 s, with the port of the debugger, which nobody uses until the end")
        app.ready()
        time.sleep(60)
        app.none("after 60 s more")
        said = page_says(app, shot=True)
        check(f"the page is the one that opened: {said['seconds']:.0f} s, {said['load']}", said["seconds"] > 60 and said["load"] == "navigate")
        ask(DEAF)
        until(15, app.screen)
        rows = app.screen()
        check(f"the hook of this page hears a sheet that is not there: {[(r['where'], r['fault']['type']) for r in rows]}", [r["fault"]["type"] for r in rows] == ["LoadError"])
        app.close("the X")
    for how in ("the X", "shutdown"):
        for n in range(3):
            app = App(f"closed by {how} with the page open, {n + 1} of 3")
            app.ready()
            app.close(how)
            app.none("after it closed")
    for n in range(3):
        app = App(f"closed by the X as soon as the app sees its window, {n + 1} of 3")
        say("the page is connected already:", bool(page_there()))
        app.close("the X")
        app.none("after it closed")


def plants() -> None:
    with planted(REFRACTION, WHOLE, ZERO) as line:
        app = App("createImageData with no width")
        app.ready()
        app.one("IndexSizeError", REFRACTION, "displacementMap", line)
        app.close("the X")
        app.unnamed()
    with planted(DEVICES, DRAW, DRAW + f" if (mirror.state.mix?.volume === 0.5) throw new RangeError('{TITLE}');") as line:
        app = App("an error in the draw of a piece, with a title in its message")
        app.ready()
        app.none("before the volume changes")
        say("the volume:", post("volume", level=0.5))
        app.one("RangeError", DEVICES, "draw", line)
        app.close("the X")
        app.private()
    planting = DRAW + f" if (mirror.state.mix?.volume === 0.5 && !globalThis.sown) {{ globalThis.sown = 1; {SOWN} throw new RangeError(M, {{ cause: new TypeError(M) }}); }}"
    with planted(DEVICES, DRAW, planting) as line, debugged():
        app = App("the same with ten texts, on lines that read as places, in the message and in that of its cause")
        app.ready()
        say("the volume:", post("volume", level=0.5))
        app.one("RangeError", DEVICES, "draw", line)
        sent = page_says(app)["sent"] or []
        check(f"the page sent {len(sent)} report, with none of the texts", len(sent) == 1 and not [s for s in (*SECRETS, ":10:20") if s in sent[0] or json.dumps(s)[1:-1] in sent[0]])
        app.close("the X")
        app.private()


def carried() -> None:
    lines = (src / REFRACTION).read_text("utf-8").splitlines()
    check("the setup carried the plant", ZERO in lines and WHOLE not in lines)
    line = lines.index(ZERO) + 1
    say(f"the plant, {REFRACTION}:{line}: {ZERO.strip()}")
    for n in range(2):
        app = App(f"the plant that came in the setup, {n + 1} of 2")
        app.ready()
        app.one("IndexSizeError", REFRACTION, "displacementMap", line)
        app.close("the X")
        app.unnamed()


def closing(asked: bool, times: int = 24) -> None:
    """Closes the app with the page open, many times, and prints each error of the app in the journal. asked: this script read a state event, and left the stream, before."""
    seen: dict[str, int] = {}
    for n in range(times):
        app = App(f"closed by the X, {n + 1} of {times}, {'after' if asked else 'with no'} read of the events by this script")
        if not until(60, page_there):
            raise RuntimeError("no page")
        time.sleep(3)
        if asked:
            state()
        app.close("the X")
        app.none("after it closed")
        for each in app.journal():
            if each["kind"] == "fault":
                what = f"{each['where']} {each['fault']['type']} opens={each['opens']}"
                if what not in seen or each["where"] == "asyncio":
                    print(f"    {json.dumps(each)}")
                seen[what] = seen.get(what, 0) + 1
    say(f"SUMMARY errors in {times} runs:", seen)


runtime = "?"
with contextlib.suppress(OSError), winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, RUNTIME) as key:
    runtime = winreg.QueryValueEx(key, "pv")[0]
say("Windows", ".".join(map(str, sys.getwindowsversion()[:3])), "WebView2", runtime)
try:
    {"healthy": healthy, "plants": plants, "carried": carried, "closes": lambda: closing(False), "asked": lambda: closing(True)}[sys.argv[2]]()
except Exception as error:
    check(f"the proof ran to its end: {type(error).__name__}: {error}", False)
    raise
finally:
    for each in wrong:
        print("WRONG", each)
    print(f"{sys.argv[2]}: {'WRONG' if wrong else 'OK'}", flush=True)
sys.exit(1 if wrong else 0)
