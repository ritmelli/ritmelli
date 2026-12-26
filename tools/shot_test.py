import asyncio
import base64
import io
import json
import runpy
import shutil
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
import shot
from aiohttp import web
from aiohttp.test_utils import TestServer

TOOL = Path(__file__).with_name("shot.py")
PC = "http://127.0.0.1:1"
PORTS = {"pc": PC, "phone": f"{PC}1", "public": f"{PC}2"}
MOCK = f"import sys; print('{json.dumps(PORTS)}', flush=True); sys.stdin.read()"
UP = """import subprocess, sys, time
held = "import sys, time; f = open(sys.argv[1], 'w'); print(flush=True); time.sleep(0.3)"
profile = sys.argv[-1].removeprefix("--user-data-dir=") + "/held"
subprocess.Popen([sys.executable, "-c", held, profile], stdout=-1).stdout.readline()
sys.stderr.write("up\\nDevTools listening on ws://127.0.0.1:{}/x\\n")
time.sleep(30)"""
RESULTS = {
    "Target.createTarget": {"targetId": "t"},
    "Target.attachToTarget": {"sessionId": "s"},
    "Page.captureScreenshot": {"data": base64.b64encode(bytes(5 << 20)).decode()},
}
READY = shot.LATER.format(shot.called(shot.LOADED))
FITS = shot.called(shot.FITS)
MISSING = shot.called(shot.MISSING)
NO_MISSING: list[str] = []
STEPS = ["--click", "#deck .bar", "--type", "#search [name=q]=a=b", "--wait", "1500"]
SAID = """PASS browser
PASS ready
PASS --click #deck .bar
PASS --type #search [name=q]=a=b
PASS --wait 1500
PASS --expect #deck .title=Three
PASS --expect body[data-role=pc]
PASS fits 1366x768
PASS texts
"""
DOM = """globalThis.Node = { TEXT_NODE: 3 };
const element = (localName, id, shown, nodes = [], box = null, select = null) => {
  const made = {
    localName, id, nodeType: 1,
    get textContent() { return [...this.childNodes].map((each) => each.data ?? each.textContent).join(""); },
    get children() { return [...this.childNodes].filter((each) => each.nodeType === 1); },
    checkVisibility: (options) => shown === true || (shown === "invisible" && !options?.visibilityProperty),
    getBoundingClientRect: () => ({ ...box }),
    closest: (name) => (name === "select" ? select : null),
  };
  const held = nodes.map((each) => each.nodeType ? each : { nodeType: 3, data: each, parentElement: made });
  made.childNodes = { length: held.length, item: (index) => held[index] ?? null, [Symbol.iterator]: () => held[Symbol.iterator]() };
  return made;
};
const list = element("select", "", true, ["Windows default (Usb mic)"]);
const found = {
  "#pairing .code": element("p", "", false, ["123456"]),
  "#devices .mic option": element("option", "", false, ["Windows default (Usb mic)"], null, list),
  "#search": element("div", "search", true, [element("div", "", false, ["One"])]),
  "#search .sub": element("span", "", true, [element("span", "", true, ["Mock"]), element("span", "", false, ["· 3:00"])]),
  "#phone #search .sub": element("span", "", true, [element("span", "", true, ["Mock"]), element("span", "", true, ["· 3:00"])]),
  "#stage #effects": element("div", "effects", "invisible", [element("button", "", "invisible", ["Echo"])]),
  "#effects": element("div", "effects", false, [element("div", "", true, ["Echo"])]),
};
const within = ([computed, ...outer]) => computed ? { computed, parentElement: within(outer) } : null;
const boxed = ({ kind = "button", id = "", shown = true, left = 0, right = 390, slid = 0, room = 376, holds = room, computed = { overflowX: "visible", overflowY: "visible" }, classes = ["pill", "lit"], inside = [] }) => {
  const box = { left, right, top: -9, bottom: 999 };
  const slide = { effect: { getComputedTiming: () => ({ endTime: 100 * slid }) }, finish: () => { box.right -= slid; } };
  return Object.assign(element(kind.split("[")[0] || "div", id, shown, [], box), {
    slide, computed, scrollWidth: holds, clientWidth: room, classList: classes, parentElement: within(inside),
    matches: (selector) => selector.split(", ").includes(kind),
  });
};
const lamp = { effect: { getComputedTiming: () => ({ endTime: Infinity }) }, finish: () => { throw new Error("no end"); } };
const dialog = ([id, left, top, right, bottom]) => element("dialog", id, true, [], { left, top, right, bottom });
let layer = [];
let boxes = [];
Object.assign(globalThis, { scrollX: 1, scrollY: 0, getComputedStyle: (each) => each.computed });
const sized = (width, height) => {
  Object.assign(globalThis, { innerWidth: width, innerHeight: height });
  document.documentElement = { scrollWidth: width + 1, scrollHeight: height + 1 };
};
globalThis.document = {
  getAnimations: () => [lamp, ...boxes.map((each) => each.slide)],
  querySelector: (selector) => found[selector] ?? null,
  querySelectorAll: (selector) => ({ "body, body *": boxes, "dialog[open], :popover-open": layer.map(dialog) })[selector],
};
sized(390, 844);
for (const code of process.argv.slice(1)) {
  let value;
  try {
    value = eval(code);
  } catch (error) {
    value = error.name;
  }
  console.log(JSON.stringify(value));
}
"""

type Started = list[tuple[list[str], subprocess.Popen[Any]]]
type Asked = tuple[str, dict[str, Any], str | None]


def started(monkeypatch: pytest.MonkeyPatch, fake: str, chrome: str | None) -> Started:
    made: Started = []
    real = subprocess.Popen
    fakes = {sys.executable: MOCK, shot.EDGE: fake, "chrome": fake}

    def popen(command: list[str], **options: Any) -> subprocess.Popen[Any]:
        faked = [sys.executable, "-c", fakes[command[0]], *command[1:]]
        assert command[0] == sys.executable or options["stdout"] == subprocess.DEVNULL
        made.append((command, real(faked, **options)))
        return made[-1][1]

    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.setattr(shutil, "which", {"google-chrome": chrome}.get)
    return made


def shoot(
    patch: pytest.MonkeyPatch,
    answers: Mapping[str, object],
    argv: list[str],
    chrome: str | None,
    shared: bool = False,
) -> tuple[int, Started, list[Asked]]:
    asked: list[Asked] = []

    async def devtools(request: web.Request) -> web.WebSocketResponse:
        socket = web.WebSocketResponse()
        await socket.prepare(request)
        async for message in socket:
            sent = json.loads(message.data)
            method, params = sent["method"], sent["params"]
            asked.append((method, params, sent.get("sessionId")))
            if (answer := answers.get(params.get("expression"))) is ...:
                continue
            value = answer() if callable(answer) else answer
            result = RESULTS.get(method, {"result": {"value": value}})
            await socket.send_json({"method": "Target.attachedToTarget"})
            await socket.send_json({"id": sent["id"], "result": result})
        return socket

    async def run() -> tuple[int, Started]:
        app = web.Application()
        app.router.add_get("/x", devtools)
        async with TestServer(app) as server:
            made = started(patch, UP.format(server.make_url("/x").port), chrome)
            given = ["--browser", str(server.make_url("/x"))] if shared else []
            return await shot.shoot(argv + given), made

    return *asyncio.run(run()), asked


def in_page(codes: list[str]) -> list[Any]:
    node = ["node", "-e", DOM, *codes]
    ran = subprocess.run(node, capture_output=True, encoding="utf-8", check=True)
    return [json.loads(line) for line in ran.stdout.splitlines()]


def options(folder: Path, size: str, role: str = "pc") -> list[str]:
    seed, out = str(folder / "seed.json"), str(folder / "shot.png")
    return ["--seed", seed, "--role", role, "--size", size, "--out", out]


def evaluated(code: str) -> Asked:
    said = {"expression": code, "awaitPromise": True, "returnByValue": True}
    return "Runtime.evaluate", said, "s"


def pressed(kind: str) -> Asked:
    said = {"type": kind, "x": 100.5, "y": 20.0, "button": "left", "clickCount": 1}
    return "Input.dispatchMouseEvent", said, "s"


@pytest.mark.timeout(10)
def test_each_step_runs_in_its_order_and_a_page_that_fits_is_shot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    pairs = [("#deck .title", "Three"), ("body[data-role=pc]", "")]
    seen = [shot.LATER.format(shot.called(shot.SEEN, *pair)) for pair in pairs]
    typed = f'({shot.FOCUSED})(...["#search [name=q]"])'
    center = shot.called(shot.CENTER, "#deck .bar")
    answers = dict.fromkeys([READY, typed, *seen], True) | {center: [100.5, 20.0]}
    flat = {
        FITS: {"width": 1367, "height": 769, "past": "", "top": "", "cut": ""},
        MISSING: NO_MISSING,
    }
    expects = ["--expect", "#deck .title=Three", "--expect", "body[data-role=pc]"]
    argv = options(tmp_path, "1366x768") + STEPS + expects
    code, made, asked = shoot(monkeypatch, answers | flat, argv, None)
    assert (code, capsys.readouterr().out) == (0, SAID)
    assert (tmp_path / "shot.png").read_bytes() == bytes(5 << 20)
    metrics = {"width": 1366, "height": 768, "deviceScaleFactor": 1, "mobile": False}
    assert asked == [
        ("Target.createTarget", {"url": "about:blank"}, None),
        ("Target.attachToTarget", {"targetId": "t", "flatten": True}, None),
        ("Emulation.setDeviceMetricsOverride", metrics, "s"),
        ("Page.enable", {}, "s"),
        ("Page.addScriptToEvaluateOnNewDocument", {"source": shot.TRACK}, "s"),
        ("Page.navigate", {"url": PC + shot.PAGE}, "s"),
        *map(evaluated, [READY, center]),
        *map(pressed, ["mousePressed", "mouseReleased"]),
        evaluated(typed),
        ("Input.insertText", {"text": "a=b"}, "s"),
        evaluated("new Promise((done) => setTimeout(done, 1500))"),
        *map(evaluated, seen),
        ("Page.captureScreenshot", {"format": "png"}, "s"),
        *map(evaluated, [FITS, MISSING]),
    ]
    (mock, first), (browser, _) = made
    flags = "--headless=new --remote-debugging-port=0 --lang=en-US --hide-scrollbars"
    assert mock == [sys.executable, "-m", "ritmelli.app", "--mock", "--seed", argv[1]]
    assert browser[:-1] == [shot.EDGE, *flags.split(), "about:blank"]
    profile = Path(browser[-1].removeprefix("--user-data-dir="))
    assert (first.stdin is not None, profile.exists()) == (True, False)


@pytest.mark.timeout(10)
def test_a_step_that_finds_nothing_and_a_page_wider_than_the_screen_fail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    clock = iter([0.0, 0.0, 0.0, 4.9, 5.0])
    monkeypatch.setattr(shot, "time", SimpleNamespace(monotonic=clock.__next__))
    cast(io.TextIOWrapper, sys.stdout).reconfigure(encoding="cp1252")
    page = {"width": 3000, "height": 844, "past": "body", "top": "", "cut": "a"}
    wide = {READY: True, FITS: page, MISSING: NO_MISSING}
    steps = ["--click", "#gone", "--type", "#gone=曲", "--expect", "#gone"]
    argv = options(tmp_path, "390x844") + steps
    code, made, asked = shoot(monkeypatch, wide, argv, "chrome")
    said = "FAIL --click #gone\nFAIL --type #gone=曲\nFAIL --expect #gone\n"
    fits = "FAIL fits 390x844: body goes past the screen\nPASS texts\n"
    assert capsys.readouterr().out == f"PASS browser\nPASS ready\n{said}{fits}"
    sent = [method for method, _, _ in asked if method.startswith("Input.")]
    assert (code, [c[0] for c, _ in made], sent) == (1, [sys.executable, "chrome"], [])
    assert (tmp_path / "shot.png").exists()


@pytest.mark.timeout(10)
def test_a_page_that_never_gets_ready_is_not_shot_and_both_processes_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    clock = iter([0.0, 9.9, 10.0])
    monkeypatch.setattr(shot, "time", SimpleNamespace(monotonic=clock.__next__))
    code, made, asked = shoot(monkeypatch, {READY: ...}, options(tmp_path, "1x1"), None)
    assert (code, capsys.readouterr().out) == (1, "PASS browser\nFAIL ready\n")
    assert (asked[-1], (tmp_path / "shot.png").exists()) == (evaluated(READY), False)
    assert [each.returncode != 0 for _, each in made] == [False, True]


@pytest.mark.timeout(5)
def test_a_browser_that_exits_before_its_address_ends_the_mock_and_exits_with_1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    made = started(monkeypatch, "pass", None)
    monkeypatch.setattr(sys, "argv", [str(TOOL), *options(tmp_path, "1366x768")])
    with pytest.raises(SystemExit) as done:
        runpy.run_path(str(TOOL), run_name="__main__")
    assert (done.value.code, capsys.readouterr().out) == (1, "FAIL browser\n")
    assert (made[0][1].returncode, (tmp_path / "shot.png").exists()) == (0, False)


@pytest.mark.timeout(10)
def test_fits_names_what_is_cut_and_only_a_public_page_may_scroll_down(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    strip, column, rolls = [
        {"overflowX": x, "overflowY": y}
        for x, y in [("auto", "hidden"), ("auto", "auto"), ("hidden", "scroll")]
    ]
    whole: list[dict[str, Any]] = [
        {"left": -1, "right": 391},
        {"right": 392, "shown": "invisible"},
        {"right": 392, "kind": "div", "holds": 378},
        {"left": -318, "inside": [column, strip]},
        {"kind": "div", "holds": 377, "computed": column},
        {"kind": "div", "holds": 378, "computed": strip},
        {"kind": "div", "holds": 378, "computed": column, "shown": "invisible"},
        {"right": 396, "slid": 5},
        {"right": 404, "slid": 14},
    ]
    controls = ["input", "select", "textarea", "a[href]", "[tabindex]"]
    past_left = {"left": -2, "computed": strip, "inside": [{}, column]}
    lost = [[{"kind": kind, **past_left}] for kind in controls]
    tight = {"kind": "div", "holds": 378, "computed": rolls}
    both = [
        {"right": 300},
        {"kind": "div", "id": "cover"},
        {"kind": "div", "id": "pane", "room": 300, "holds": 302, "computed": column},
        {"id": "mute", "right": 322, "classes": ["key"]},
        {"holds": 378, "computed": column},
    ]
    pages = [whole, *lost, [tight], both]
    codes = [f"(boxes = {json.dumps(each)}.map(boxed), {FITS})" for each in pages]
    codes[-1] = f"(sized(320, 640), {codes[-1]})"
    *found, last = in_page(codes)
    tags = ["input", "select", "textarea", "a", "div"]
    past = [f"{tag}.pill.lit goes past the screen" for tag in tags]
    narrow = "div.pill.lit is narrower than what it holds"
    assert [each["cut"] for each in found] == ["", *past, narrow]
    page = {"width": 390, "height": 602, "past": "main", "top": "", "cut": ""}
    sizes = [("pc", 899), ("public", 899), ("public", 900)]
    ok = [shot.fit(page, role, width, 600) for role, width in sizes]
    ok.append(shot.fit(last | {"width": 901}, "public", 899, 640))
    assert ok == [False, True, False, False]
    assert capsys.readouterr().out.endswith(": div#cover goes past the screen\n")
    cut = "button#mute.key goes past the screen, div#pane.pill.lit is narrower than"
    front = last | {"top": "dialog"}
    shots = [
        (1, "phone", "390x600", page, "FAIL fits 390x600: main goes past the screen"),
        (0, "public", "390x600", page, "PASS fits 390x600"),
        (1, "phone", "320x640", last, f"FAIL fits 320x640: {cut} what it holds"),
        (1, "pc", "320x640", front, "FAIL fits 320x640: dialog goes past the screen"),
    ]
    for code, role, size, seen, fits in shots:
        answers = {READY: True, FITS: seen, MISSING: NO_MISSING}
        with monkeypatch.context() as patch:
            made = shoot(patch, answers, options(tmp_path, size, role), None)
        said = f"PASS browser\nPASS ready\n{fits}\nPASS texts\n"
        assert (made[0], capsys.readouterr().out) == (code, said)
        opened = {"url": PORTS[role] + shot.PAGE}
        assert ("Page.navigate", opened, "s") in made[2]


@pytest.mark.timeout(5)
def test_a_text_on_a_hidden_element_and_an_open_dialog_past_the_screen_fail(
    capsys: pytest.CaptureFixture[str],
) -> None:
    seen = [
        ("#pairing .code", "123456"),
        ("#devices .mic option", "Usb mic"),
        ("#search", "One"),
        ("#search .sub", "Mock· 3:00"),
        ("#phone #search .sub", "Mock· 3:00"),
        ("#stage #effects", "Echo"),
        ("#effects", "Echo"),
    ]
    layers = [
        [["edge", -1, -1, 391, 845]],
        [["left", -2, 0, 100, 100]],
        [["top", 0, -2, 100, 100]],
        [["", 0, 0, 392, 100]],
        [["edge", 0, 0, 100, 100], ["bottom", 0, 0, 100, 846]],
    ]
    codes = [shot.called(shot.SEEN, *pair) for pair in seen]
    codes += [f"(layer = {json.dumps(each)}, {FITS})" for each in layers]
    *found, bottom = in_page(codes)
    page = {"width": 391, "height": 845, "past": "", "cut": ""}
    tops = ["", "dialog#left", "dialog#top", "dialog"]
    shown = [False, True, False, False, True, False, True]
    assert found == [*shown, *(page | {"top": top} for top in tops)]
    sizes = [("phone", 390, 844), ("pc", 1366, 900)]
    assert [shot.fit(bottom, *each) for each in sizes] == [False, False]
    said = "FAIL fits {}: dialog#bottom goes past the screen\n"
    assert capsys.readouterr().out == said.format("390x844") + said.format("1366x900")
