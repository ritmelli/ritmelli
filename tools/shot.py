import asyncio
import base64
import contextlib
import io
import itertools
import json
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections.abc import Generator, Mapping
from pathlib import Path
from subprocess import DEVNULL, PIPE
from typing import IO, Any, cast

import aiohttp

from ritmelli.ports.session.local_app import REMOTE, REQUEST_ID
from ritmelli.transports.screen import PAGE

ANSWER = 10.0
LOAD = 30.0
START = 60.0
EXPECT = 5.0
DESK = 900
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
MOCK = (sys.executable, "-m", "ritmelli.app", "--mock", "--seed")
FLAGS = ("--headless=new", "--remote-debugging-port=0", "about:blank")
NEEDED = ("--seed", "--role", "--size")
OPTIONS = (*NEEDED, "--out", "--browser", "--lang")
TAKES = {"--touch": 0, "--offline": 0, "--send": 3}
LISTENING = b"DevTools listening on "
PAIR = re.compile(r"((?:[^=\[]|\[[^\]]*\])*)=(.*)")
MOUSE = {"button": "left", "clickCount": 1}
PRESS = ("mousePressed", "mouseMoved", "mouseReleased")
TOUCH = ("touchStart", "touchMove", "touchEnd")
KEYS = {
    "Tab": ("Tab", "Tab", 9),
    "Escape": ("Escape", "Escape", 27),
    "Space": (" ", "Space", 32),
    "End": ("End", "End", 35),
    "PageDown": ("PageDown", "PageDown", 34),
    **{n: (n, f"Digit{n}", ord(n)) for n in "0123456789"},
}
SCREEN = {"deviceScaleFactor": 1, "mobile": False}
LATER = "new Promise((done) => setTimeout(done, 50)).then(() => {})"
WAIT = "new Promise((done) => setTimeout(done, {}))"
MATCHES = "(query) => matchMedia(query).matches"
LOADED = "() => document.body?.dataset.ready === '1'"
SEEN = """(selector, text) => {
  const element = document.querySelector(selector);
  const shown = (node) => (node.parentElement.closest("select") ?? node.parentElement).checkVisibility({ visibilityProperty: true });
  const seen = (node) => node.nodeType === Node.TEXT_NODE ? (shown(node) ? node.data : "") : [...node.childNodes].map(seen).join("");
  return seen(element).includes(text);
}"""
LANDED = 'globalThis[Symbol.for("ritmelli.landed")]'
CENTER = f"""async (selector) => {{
  const found = () => document.querySelector(selector);
  const read = () => {{
    found()?.scrollIntoView({{ block: "center" }});
    return found()?.getBoundingClientRect() ?? {{}};
  }};
  const end = performance.now() + 1000;
  let [last, box] = [null, read()];
  while (JSON.stringify(last) !== JSON.stringify(box) && performance.now() < end) {{
    last = box;
    await new Promise((done) => setTimeout(done, 50));
    box = read();
  }}
  const point = [box.x + box.width / 2, box.y + box.height / 2];
  if (!found()?.contains(document.elementFromPoint(...point))) return false;
  {LANDED} = false;
  const heard = (event) => {{ {LANDED} = found()?.contains(event.target); }};
  addEventListener("pointerdown", heard, {{ capture: true, once: true }});
  return point;
}}"""
STYLED = """(selector, name, wanted) => {
  const element = document.querySelector(selector);
  return Boolean(element) && getComputedStyle(element).getPropertyValue(name) === wanted;
}"""
FOCUSED = """(selector) => {
  const field = document.querySelector(selector);
  field?.select();
  return Boolean(field);
}"""
FITS = """() => {
  for (const each of document.getAnimations()) if (each.effect.getComputedTiming().endTime !== Infinity) each.finish();
  const all = [...document.querySelectorAll("body, body *")].map((each) => [each, each.getBoundingClientRect()]);
  const [past] = all.find(([, box]) => box.right + scrollX > innerWidth + 1) ?? all.find(([, box]) => box.bottom + scrollY > innerHeight + 1) ?? [];
  const beyond = (box, { left, top, right, bottom }) => box.left < left - 1 || box.top < top - 1 || box.right > right + 1 || box.bottom > bottom + 1;
  const screen = { left: 0, top: 0, right: innerWidth, bottom: innerHeight };
  const top = [...document.querySelectorAll("dialog[open], :popover-open")].find((each) => beyond(each.getBoundingClientRect(), screen));
  const name = (each) => each ? each.localName + (each.id && "#" + each.id) : "";
  const shown = (each) => each.checkVisibility({ visibilityProperty: true });
  const scrolls = (each, axis) => ["auto", "scroll"].includes(getComputedStyle(each)[axis]);
  const sideways = (each) => each && ((scrolls(each, "overflowX") && !scrolls(each, "overflowY")) || sideways(each.parentElement));
  const lost = all.find(([each, box]) => (box.left < -1 || box.right > innerWidth + 1) && each.matches("button, input, select, textarea, a[href], [tabindex]") && shown(each) && !sideways(each.parentElement));
  const tight = all.find(([each]) => each.scrollWidth > each.clientWidth + 1 && scrolls(each, "overflowY") && shown(each));
  const key = (each) => each && (each.matches("button, label") ? each : getComputedStyle(each).overflowX === "visible" ? key(each.parentElement) : null);
  const spills = (each, box) => box && shown(each) && [...each.childNodes].some((node) => {
    const range = document.createRange();
    range.selectNodeContents(node);
    const text = range.getBoundingClientRect();
    return node.nodeType === Node.TEXT_NODE && text.width > 0 && beyond(text, box);
  });
  const spilled = all.find(([each]) => spills(each, key(each)?.getBoundingClientRect()));
  const named = ([each]) => [name(each), ...each.classList].join(".");
  const cut = [lost && `${named(lost)} goes past the screen`, tight && `${named(tight)} is narrower than what it holds`, spilled && `${named([key(spilled[0])])} is smaller than its text`].filter(Boolean).join(", ");
  const page = document.documentElement;
  return { width: page.scrollWidth, height: page.scrollHeight, past: name(past), top: name(top), cut };
}"""
MISSING_TEXTS = 'globalThis[Symbol.for("ritmelli.missingTexts")]'
TRACK = f"{MISSING_TEXTS} = new Set()"
MISSING = f"""() => {{
  const missing = [...{MISSING_TEXTS}];
  const shown = [
    document.body.textContent,
    ...[...document.querySelectorAll("body, body *")].flatMap((each) => [
      each.getAttribute("aria-label"),
      each.getAttribute("title"),
      each.getAttribute("aria-valuetext"),
    ]),
  ];
  return missing.filter((key) => shown.some((text) => text?.includes(key)));
}}"""


def called(function: str, /, *args: str) -> str:
    return f"({function})(...{json.dumps(args)})"


def split(value: str, /) -> tuple[str, str]:
    found = PAIR.fullmatch(value)
    return (found[1], found[2]) if found else (value, "")


def said(ok: bool, what: str, /) -> bool:
    print("PASS" if ok else "FAIL", what)
    return ok


def fit(seen: dict[str, Any], role: str, width: int, height: int, /) -> bool:
    scrolls = role == "public" and width < DESK
    page = seen["width"] <= width + 1 and (scrolls or seen["height"] <= height + 1)
    past = f"{seen['top'] or seen['past']} goes past the screen"
    wrong = seen["cut"] if page and not seen["top"] else past
    return said(not wrong, f"fits {width}x{height}{wrong and f': {wrong}'}")


def texts(missing: list[str] | None, /) -> bool:
    shown = f": {', '.join(missing)}" if missing else ""
    return said(missing == [], f"texts{shown}")


class Tab:
    def __init__(
        self,
        socket: aiohttp.ClientWebSocketResponse,
        ports: Mapping[str, str],
        mock: "subprocess.Popen[bytes]",
        /,
    ) -> None:
        self.socket = socket
        self.ports = ports
        self.mock = mock
        self.session: dict[str, str] = {}
        self.context: dict[str, str] = {}
        self.ids = itertools.count()
        self.touch = False
        self.features: dict[str, str] = {}

    async def call(
        self, method: str, args: Mapping[str, object], /, seconds: float = ANSWER
    ) -> dict[str, Any]:
        sent = {"id": next(self.ids), "method": method, "params": args, **self.session}
        await self.socket.send_json(sent)
        async with asyncio.timeout(seconds):
            while (reply := await self.socket.receive_json()).get("id") != sent["id"]:
                pass
        return reply.get("result", {})

    async def value(self, code: str, /, seconds: float = ANSWER) -> Any:
        evaluate = {"expression": code, "awaitPromise": True, "returnByValue": True}
        reply = await self.call("Runtime.evaluate", evaluate, seconds)
        return reply.get("result", {}).get("value")

    async def until(self, seconds: float, check: str, /) -> bool:
        end, found = time.monotonic() + seconds, False
        while not found and (left := end - time.monotonic()) > 0:
            with contextlib.suppress(TimeoutError):
                found = bool(await self.value(LATER.format(check), left))
        return found

    def hand(
        self, phase: int, x: float, y: float, /
    ) -> tuple[str, Mapping[str, object]]:
        if not self.touch:
            mouse = {"type": PRESS[phase], "x": x, "y": y} | MOUSE
            return "Input.dispatchMouseEvent", mouse
        points = [{"x": x, "y": y}] if phase < 2 else []
        return "Input.dispatchTouchEvent", {"type": TOUCH[phase], "touchPoints": points}

    async def gesture(self, selector: str, moves: tuple[float, ...], /) -> bool:
        if not (point := await self.value(called(CENTER, selector))):
            return False
        x, y = point
        await self.call(*self.hand(0, x, y))
        landed = bool(await self.value(LANDED))
        for phase, at in [*((1, x + dx) for dx in moves), (2, x + sum(moves))]:
            await self.call(*self.hand(phase, at, y))
        return landed

    async def click(self, selector: str, /) -> bool:
        return await self.gesture(selector, ())

    async def drag(self, value: str, /) -> bool:
        selector, _, dx = value.rpartition(":")
        return await self.gesture(selector, (float(dx),))

    async def touched(self) -> bool:
        await self.call("Emulation.setTouchEmulationEnabled", {"enabled": True})
        self.touch = True
        return True

    async def pressed(self, name: str, /) -> bool:
        key, code, number = KEYS[name]
        sent = {"key": key, "code": code, "windowsVirtualKeyCode": number}
        for kind in ("keyDown", "keyUp"):
            await self.call("Input.dispatchKeyEvent", {"type": kind, **sent})
        return True

    async def typed(self, value: str, /) -> bool:
        selector, text = split(value)
        if found := bool(await self.value(called(FOCUSED, selector))):
            await self.call("Input.insertText", {"text": text})
        return found

    async def sent(self, role: str, name: str, args: str, /) -> bool:
        remote = role == "remote"
        url = f"{self.ports['pc' if remote else role]}/api/command/{name}"
        headers = (
            {REMOTE: self.ports[role], REQUEST_ID: uuid.uuid4().hex} if remote else {}
        )
        async with (
            aiohttp.ClientSession(headers=headers) as http,
            http.post(url, data=args) as reply,
        ):
            return reply.ok

    async def offline(self) -> bool:
        cast(IO[bytes], self.mock.stdin).close()
        return await asyncio.to_thread(self.mock.wait, ANSWER) == 0

    async def waited(self, ms: str, /) -> bool:
        await self.value(WAIT.format(int(ms)), ANSWER + int(ms) / 1000)
        return True

    async def media(self, value: str, /) -> bool:
        name, wanted = split(value)
        self.features[name] = wanted
        features = [{"name": n, "value": v} for n, v in self.features.items()]
        await self.call("Emulation.setEmulatedMedia", {"features": features})
        return bool(await self.value(called(MATCHES, f"({name}: {wanted})")))

    async def expect(self, value: str, /) -> bool:
        return await self.until(EXPECT, called(SEEN, *split(value)))

    async def styled(self, value: str, /) -> bool:
        left, wanted = split(value)
        selector, _, name = left.rpartition(":")
        return await self.until(EXPECT, called(STYLED, selector, name, wanted))

    async def shown(
        self, url: str, given: dict[str, str], steps: list[tuple[str, list[str]]], /
    ) -> int:
        width, height = map(int, given["--size"].split("x"))
        blank = {"url": "about:blank", **self.context}
        target = await self.call("Target.createTarget", blank)
        attach = {"targetId": target["targetId"], "flatten": True}
        attached = await self.call("Target.attachToTarget", attach)
        self.session = {"sessionId": attached["sessionId"]}
        metrics = {"width": width, "height": height, **SCREEN}
        await self.call("Emulation.setDeviceMetricsOverride", metrics)
        hidden = {"hidden": given["--role"] != "pc"}
        await self.call("Emulation.setScrollbarsHidden", hidden)
        language = {"userAgent": "", "acceptLanguage": given.get("--lang", "en-US")}
        await self.call("Emulation.setUserAgentOverride", language)
        await self.call("Page.enable", {})
        await self.call("Page.addScriptToEvaluateOnNewDocument", {"source": TRACK})
        await self.call("Page.navigate", {"url": url})
        if not said(await self.until(LOAD, called(LOADED)), "ready"):
            return 1
        passed = [
            said(await STEPS[word](self, *values), " ".join([word, *values]))
            for word, values in steps
        ]
        if "--out" in given:
            shot = await self.call("Page.captureScreenshot", {"format": "png"})
            Path(given["--out"]).write_bytes(base64.b64decode(shot["data"]))
        seen = await self.value(called(FITS))
        passed.append(fit(seen, given["--role"], width, height))
        passed.append(texts(await self.value(called(MISSING))))
        return int(not all(passed))

    async def isolated(
        self, url: str, given: dict[str, str], steps: list[tuple[str, list[str]]], /
    ) -> int:
        self.context = await self.call(
            "Target.createBrowserContext", {"disposeOnDetach": True}
        )
        try:
            return await self.shown(url, given, steps)
        finally:
            self.session = {}
            await self.call("Target.disposeBrowserContext", self.context)


STEPS = {
    "--click": Tab.click,
    "--drag": Tab.drag,
    "--touch": Tab.touched,
    "--key": Tab.pressed,
    "--type": Tab.typed,
    "--send": Tab.sent,
    "--offline": Tab.offline,
    "--wait": Tab.waited,
    "--media": Tab.media,
    "--expect": Tab.expect,
    "--expect-style": Tab.styled,
}


def parsed(argv: list[str], /) -> list[tuple[str, list[str]]]:
    words = iter(argv)
    return [(word, [*itertools.islice(words, TAKES.get(word, 1))]) for word in words]


def misread(word: str, values: list[str], /) -> str:
    known = {*OPTIONS, *STEPS}
    if word not in known:
        return f"unknown option {word}"
    kept = [value for value in values if value not in known]
    return f"no value for {word}" if len(kept) < TAKES.get(word, 1) else ""


def browser(profile: str, /) -> list[str]:
    return [shutil.which("google-chrome") or EDGE, *FLAGS, f"--user-data-dir={profile}"]


def printed(
    child: "subprocess.Popen[bytes]", lines: IO[bytes], start: bytes, /
) -> bytes | None:
    found: queue.Queue[bytes] = queue.Queue()
    wanted = (line for line in lines if line.startswith(start))
    threading.Thread(target=lambda: found.put(next(wanted, b""))).start()
    try:
        line = found.get(timeout=START)
    except queue.Empty:
        child.kill()
        line = None
    return line


@contextlib.contextmanager
def opened() -> Generator[str]:
    with (
        tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile,
        subprocess.Popen(browser(profile), stdout=DEVNULL, stderr=PIPE) as edge,
    ):
        try:
            lines = cast(IO[bytes], edge.stderr)
            found = printed(edge, lines, LISTENING) or b""
            if found:
                threading.Thread(target=lines.read).start()
            yield found.removeprefix(LISTENING).strip().decode()
        finally:
            edge.kill()


async def shoot(argv: list[str], /) -> int:
    cast(io.TextIOWrapper, sys.stdout).reconfigure(
        encoding="utf-8", line_buffering=True
    )
    pairs = parsed(argv)
    misreads = [line for line in itertools.starmap(misread, pairs) if line]
    wrong = misreads[:1] or [f"no {word}" for word in NEEDED if word not in dict(pairs)]
    if wrong:
        print("tools/shot.py:", ", ".join(wrong), file=sys.stderr)
        return 2
    given = {word: values[0] for word, values in pairs if word in OPTIONS}
    steps = [pair for pair in pairs if pair[0] not in OPTIONS]
    shared = "--browser" in given
    with (
        subprocess.Popen([*MOCK, given["--seed"]], stdin=PIPE, stdout=PIPE) as mock,
        contextlib.nullcontext(given["--browser"]) if shared else opened() as address,
    ):
        line = printed(mock, cast(IO[bytes], mock.stdout), b"")
        if line is None:
            raise TimeoutError(f"the mock printed no ports in {START} s")
        ports = json.loads(line)
        async with contextlib.AsyncExitStack() as stack:
            session = await stack.enter_async_context(aiohttp.ClientSession())
            try:
                socket = await stack.enter_async_context(
                    session.ws_connect(address, max_msg_size=0)
                )
            except aiohttp.ClientError:
                said(False, "browser")
                return 1
            said(True, "browser")
            url = ports[given["--role"]] + PAGE
            tab = Tab(socket, ports, mock)
            return await (tab.isolated if shared else tab.shown)(url, given, steps)


if __name__ == "__main__":
    if sys.argv[1:] != ["--open"]:
        sys.exit(asyncio.run(shoot(sys.argv[1:])))
    with opened() as address:
        print(address, flush=True)
        sys.stdin.read()
