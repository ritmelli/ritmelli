"""Throwaway measure. The time to the page of two apps, one after the other, and what WebView2 does while a start that cannot work is not told yet."""

import asyncio
import contextlib
import ctypes
import os
import re
import time
import winreg
from ctypes import wintypes
from statistics import median, quantiles

from drive import EACH, PORT, SITE, App, cause, check, children, faults_of, kill, kind_of, processes, run, say, until, user32

POLICY = r"SOFTWARE\Policies\Microsoft\Edge\WebView2\AdditionalBrowserArguments"
iphlpapi = ctypes.WinDLL("iphlpapi")
why: list[str] = []
shapes: list[tuple[str, dict[str, int]]] = []
twice: list[str] = []
ASK = """(() => { const [n] = performance.getEntriesByType('navigation'), [p] = performance.getEntriesByName('first-contentful-paint');
  return { href: location.href, origin: performance.timeOrigin, loaded: n ? n.loadEventEnd : 0, painted: p ? p.startTime : 0, how: n && n.type, history: history.length }; })()"""


async def _page() -> dict | None:
    import aiohttp

    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5)) as session:
        async with session.get(f"http://127.0.0.1:{PORT}/json") as answer:
            pages = [each for each in await answer.json(content_type=None) if each["type"] == "page"]
        if len(pages) != 1 or not pages[0]["url"].startswith(SITE):
            raise RuntimeError(f"pages: {[each['url'] for each in pages]}")
        async with session.ws_connect(pages[0]["webSocketDebuggerUrl"]) as socket:
            await socket.send_json({"id": 1, "method": "Runtime.evaluate", "params": {"expression": ASK, "returnByValue": True}})
            while (got := await socket.receive_json(timeout=5)).get("id") != 1:
                pass
    found = got["result"]["result"].get("value")
    why.append(f"the page says {found}")
    return found if found and found["loaded"] and found["href"].startswith(SITE) else None


def page() -> dict | None:
    try:
        return asyncio.run(_page())
    except Exception as error:
        why.append(f"{type(error).__name__}: {error}")
    return None


@contextlib.contextmanager
def debugged():
    """The policy of the machine that gives WebView2 more arguments. The environment does not reach a WebView2 that the app gives its own arguments. The key goes at the end."""
    with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, POLICY, 0, winreg.KEY_WRITE) as key:
        for name in ("ritmelli.exe", "pythonw.exe", "*"):
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, f"--remote-debugging-port={PORT}")
    try:
        yield
    finally:
        winreg.DeleteKey(winreg.HKEY_LOCAL_MACHINE, POLICY)


def asked(app: App) -> bool:
    """Whether another process, the network one of WebView2, is connected to the app. Nothing of this proof talks to the app meanwhile."""
    size = wintypes.DWORD(0)
    iphlpapi.GetExtendedTcpTable(None, ctypes.byref(size), False, 2, 5, 0)
    held = ctypes.create_string_buffer(size.value + 4096)
    size.value = len(held)
    if iphlpapi.GetExtendedTcpTable(held, ctypes.byref(size), False, 2, 5, 0):
        return False
    count = int.from_bytes(held.raw[:4], "little")
    rows = (wintypes.DWORD * 6 * count).from_buffer(held, 4)
    return any(int.from_bytes(int(port & 0xFFFF).to_bytes(2, "little"), "big") == 8799 and pid not in (app.pid, os.getpid(), 0) for _, _, _, _, port, pid in rows)


def marks(app: App) -> list[tuple[float, str]]:
    return [(float(at), what) for at, what in re.findall(r"proof: ([\d.]+) ms, (.+)", app.err())]


def started(name: str, command, tree) -> dict[str, float]:
    """One ordinary start. Three clocks tell the time to the page: the connection of WebView2 to the app, the page itself, through the debugger, and, from the source, what pywebview hears."""
    app = App(f"item 2, {name}", command, tree, at_once=True)
    took = {"window": app.shown * 1000 - app.began * 1000}
    end = time.monotonic() + 40
    while not asked(app):
        if time.monotonic() > end:
            raise RuntimeError(f"WebView2 did not ask for the page in 40 s\n{app.err()}")
        time.sleep(0.003)
    took["page asked"] = (time.perf_counter() - app.clock) * 1000
    why.clear()
    first = until(10, page)
    time.sleep(3)
    if first:
        again = page()
        same = bool(again) and again["origin"] == first["origin"] and again["how"] == "navigate"
        say(f"3 s later the debugger sees {'the same page' if same else 'another load of the page'}: {first} {again}")
        if not same:
            twice.append(name)
        last = again or first
        for what, at in (("page begins", 0.001), ("painted", last["painted"]), ("loaded", last["loaded"])):
            if at:
                took[what] = last["origin"] + at - app.began * 1000
    else:
        say("the debugger does not answer:", why[-1:])
        say("the browser:", [p["CommandLine"] for p in app.page() if kind_of(p) == "browser"])
    app.x()
    told = app.journal()
    check("no fault of the window and no child line of page", not faults_of(told) and not children(told))
    check(f"the end line says {cause(told)}", cause(told) == "closed")
    if seen := marks(app):
        what = [each for _, each in seen]
        check("pywebview hears one start, and the page loads once", [what.count(each) for each in ("pywebview hears that WebView2 started", "pywebview hears that WebView2 failed", "the page starts to load", "the page loaded")] == [1, 0, 1, 1])
        at = {each: when for when, each in seen}
        took["page loaded, by pywebview"] = at["the page loaded"] - app.clock * 1000
        took["made to loaded"] = at["the page loaded"] - at["the page is made"]
        took["before_show of show"] = at["the before_show of show ended"] - at["the before_show of show starts"]
    say("ms:", {each: round(ms, 2) for each, ms in took.items()})
    return took


def paired(head, base, pairs: int, before=lambda name: None) -> None:
    """One of each in turn. The order changes at each pair, so neither is always the second. The first start of the machine does not count."""
    given = {"head": head, "base": base}
    rows: dict[str, list[dict[str, float]]] = {"head": [], "base": []}
    before("base")
    run("item 2, the first start, not counted", started, "base, not counted", *base)
    for turn in range(pairs):
        for name in ("head", "base") if turn % 2 else ("base", "head"):
            before(name)
            if took := run(f"item 2, {name}, {turn + 1} of {pairs}", started, f"{name}, {turn + 1} of {pairs}", *given[name]):
                rows[name].append(took)
    say("SUMMARY starts where the debugger saw another load of the page:", twice)
    for what in dict.fromkeys(each for took in rows["base"] for each in took):
        h, b = ([each[what] for each in rows[name] if what in each] for name in ("head", "base"))
        if min(len(h), len(b)) < pairs:
            check(f"{what}: {len(h)} of the head and {len(b)} of the base", False)
            continue
        low, _, high = quantiles(b, n=4)
        apart = median(h) - median(b)
        for name, each in (("head", h), ("base", b)):
            say(f"SUMMARY {what}, {name}, {len(each)} starts: median {median(each):.1f} ms, {min(each):.1f} to {max(each):.1f}; {', '.join(f'{ms:.0f}' for ms in each)}")
        say(f"SUMMARY {what}: head minus base {apart:+.1f} ms; the middle half of the base goes from {low:.1f} to {high:.1f}, {high - low:.1f} ms; its odd starts against its even ones {median(b[::2]) - median(b[1::2]):+.1f} ms")
        if what in ("page asked", "painted", "loaded", "page loaded, by pywebview"):
            check(f"{what}: the medians are no further apart than the middle half of the base", abs(apart) <= high - low)


def titles(normal: dict[str, int]) -> None:
    """Each window of item 3 against the one of a WebView2 that starts."""
    say("the window of a WebView2 that starts:", normal)
    for name, shape in shapes:
        check(f"the title bar is there, {name}: {shape}", shape["page_under_top"] - normal["page_under_top"] >= shape["caption"] - 2 and shape["maximized"] == normal["maximized"])


def dialogs(pids: set[int]) -> list[str]:
    """The visible windows of these processes, each with its class, its title and the texts in it."""
    found = []

    def text(hwnd) -> str:
        held = ctypes.create_unicode_buffer(200)
        user32.GetWindowTextW(hwnd, held, 200)
        return held.value

    def one(hwnd, _):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids and user32.IsWindowVisible(hwnd):
            named = ctypes.create_unicode_buffer(80)
            user32.GetClassNameW(hwnd, named, 80)
            inside = []
            user32.EnumChildWindows(hwnd, EACH(lambda child, _: inside.append(text(child)) or True), 0)
            found.append(f"pid {pid.value} {named.value} {text(hwnd)!r} {[each for each in inside if each]}")
        return True

    user32.EnumWindows(EACH(one), 0)
    return found


def browsers() -> dict[int, str]:
    """Each process of WebView2 of the machine, with its type, its parent and the end of its data folder."""
    return {
        pid: f"{kind_of(p)} under {p['ParentProcessId']}, data {re.sub(r'.*(draft-[^ ]+).*', r'\1', p['CommandLine'] or '?')[-60:]}"
        for pid, p in processes().items()
        if p["Name"].lower() == "msedgewebview2.exe"
    }


def late(name: str, command, tree) -> float | None:
    """The data folder of WebView2 cannot be made: a file has its name. Tells what each process of WebView2 does until the failure is told."""
    say("processes of WebView2 before:", browsers())
    app = App(f"item 3, {name}", command, tree, taken="janela", at_once=True)
    since, last, heard = time.time(), None, None
    while time.time() - since < 100:
        now = browsers()
        seen = now, dialogs(set(now))
        if seen != last:
            say(f"{time.time() - app.shown:.1f} s after the window: {seen}")
            last = seen
        if "initialization failed" in app.err():
            heard = time.time() - app.shown
            break
        time.sleep(0.2)
    time.sleep(2)
    shapes.append((name, app.shape()))
    say("the window:", shapes[-1][1])
    say("processes of WebView2 after the failure:", browsers())
    app.x()
    told = app.show()
    faults = [(f["where"], f["fault"]["type"], f["opens"]) for f in faults_of(told)]
    check(f"the faults of the window: {faults}", faults == [("window.started", "COMException", True)])
    check(f"pywebview heard {app.err().count('initialization failed')} failure", app.err().count("initialization failed") == 1)
    for at, what in marks(app):
        print(f"    {at:.0f} ms, {what}")
    for line in app.err().splitlines():
        if "0x8" in line:
            print(f"    {line[:200]}")
    say(f"SUMMARY item 3, {name}: heard at most {heard and round(heard, 1)} s after the window")
    return heard


def clean() -> None:
    """Ends each process of WebView2 that a run of this proof left. The runner opens none of its own, which the first list shows."""
    left = browsers()
    say("ending the processes of WebView2 left:", {pid: (what, kill(pid, 1)) for pid, what in left.items()})
    time.sleep(2)
