import asyncio
import contextlib
import io
import json
import queue
import runpy
import shutil
import socket
import sys
import threading
from collections.abc import Generator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest
import shot
import shot_test
from shot_test import READY, TOOL, evaluated, options, shoot, started

CONTEXT = {"browserContextId": "c"}
LISTENS = """import sys, time
sys.stderr.write("DevTools listening on ws://127.0.0.1:9/x\\n")
sys.stderr.flush()
time.sleep(30)"""
SILENT = "import time; time.sleep(30)"
ECHO = "import sys; print(open(sys.argv[1]).read(), flush=True); sys.stdin.read()"
STORED = ["--expect", "body=empty then written"]
STORE = b"""<!doctype html><body><script>
const before = localStorage.getItem("shot") ?? "empty";
localStorage.setItem("shot", "written");
document.body.textContent = `${before} then ${localStorage.getItem("shot")}`;
document.body.dataset.ready = "1";
</script>"""
STYLE = """<style>
body, p, input, dialog { margin: 0; } p { position: absolute; top: 0; }
.column { overflow-y: auto; } .reel { overflow-y: scroll; } #Pane { overflow: hidden scroll; }
.strip { overflow: auto hidden; } .belt { overflow: scroll hidden; }
.shut { overflow: hidden; } .clip { overflow: clip; }
.unseen { visibility: hidden; } .faint { opacity: 0; }
@keyframes slide { from { translate: 14px; } } .slides { animation: slide 100s 2; }
@keyframes nudge { from { translate: 5px; } } .nudges { animation: nudge 500ms paused; }
@keyframes settle { to { translate: -14px; } } .settles { animation: settle 100s forwards; }
.rises { transition: translate 100s; @starting-style { translate: 14px; } }
.spins { animation: slide 1s infinite; }
</style>"""
INSTALLED = shutil.which("google-chrome") or Path(shot.EDGE).exists()


class Page(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(STORE)


@contextlib.contextmanager
def opened() -> Generator[tuple[str, str]]:
    with (
        ThreadingHTTPServer(("127.0.0.1", 0), Page) as server,
        shot.opened() as address,
    ):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", address
        finally:
            server.shutdown()


async def filled(tab: shot.Tab, html: str, /) -> bool:
    page = json.dumps(STYLE + html)
    await tab.value(f"void (document.body.innerHTML = {page}, scrollTo(1, 1))")
    return True


def sized(width: int, height: int) -> str:
    return f'<p id=Page class=full style="width: {width}px; height: {height}px"></p>'


def at(left: float, right: float, tag: str = "button", style: str = "") -> str:
    place = f"position: fixed; left: {left}px; width: {right - left}px"
    look = f"box-sizing: border-box; {style}"
    return f'<{tag} style="{place}; {look}"></{tag.split()[0]}>'


def held(kind: str, inside: str) -> str:
    return f"<div class={kind}>{inside}</div>"


def roll(names: str, room: int, holds: int) -> str:
    inside = f'<div style="width: {holds}px; height: 9px"></div>'
    return f'<div {names} style="width: {room}px; border: 3px solid">{inside}</div>'


def worded(place: str, tag: str = "button", inside: str = "b") -> str:
    box = "position: fixed; left: 50px; top: 50px; width: 50px; height: 50px"
    start = f'<{inside} style="position: absolute; {place}">'
    text = f"<span>{start}<i></i>Key<i></i></{inside.split()[0]}></span>"
    return f'<{tag} style="{box}; padding: 0; border: 0"> {text} </{tag.split()[0]}>'


@pytest.mark.timeout(10)
def test_a_shot_in_an_open_browser_starts_only_its_mock_and_closes_its_own_context(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(shot, "LOAD", 0.2)
    monkeypatch.setitem(shot_test.RESULTS, "Target.createBrowserContext", CONTEXT)
    argv = options(tmp_path, "1x1")
    code, made, asked = shoot(monkeypatch, {READY: ...}, argv, None, shared=True)
    assert (code, capsys.readouterr().out) == (1, "PASS browser\nFAIL ready\n")
    assert [command for command, _ in made] == [[*shot.MOCK, argv[1]]]
    assert [*asked[:2], *asked[-2:]] == [
        ("Target.createBrowserContext", {"disposeOnDetach": True}, None),
        ("Target.createTarget", {"url": "about:blank"} | CONTEXT, None),
        evaluated(READY),
        ("Target.disposeBrowserContext", CONTEXT, None),
    ]


@pytest.mark.timeout(10)
def test_a_shot_in_a_browser_that_is_gone_fails_its_browser_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    started(monkeypatch, "pass", None)
    with socket.socket() as refusing:
        refusing.bind(("127.0.0.1", 0))
        port = refusing.getsockname()[1]
        argv = [*options(tmp_path, "1x1"), "--browser", f"ws://127.0.0.1:{port}/x"]
        code = asyncio.run(shot.shoot(argv))
    assert (code, capsys.readouterr().out) == (1, "FAIL browser\n")


@pytest.mark.timeout(10)
def test_a_browser_and_a_mock_that_print_nothing_are_ended_after_the_wait_for_a_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    waited: list[float | None] = []

    class Shortened(queue.Queue[bytes]):
        def get(self, block: bool = True, timeout: float | None = None) -> bytes:
            waited.append(timeout)
            return super().get(block, 0.5)

    shortened = SimpleNamespace(Queue=Shortened, Empty=queue.Empty)
    monkeypatch.setattr(shot, "queue", shortened)
    monkeypatch.setattr(shot_test, "MOCK", SILENT)
    started(monkeypatch, SILENT, None)
    with pytest.raises(TimeoutError, match=r"^the mock printed no ports in 60\.0 s$"):
        asyncio.run(shot.shoot(options(tmp_path, "1x1")))
    assert waited == [60.0, 60.0]


@pytest.mark.timeout(10)
def test_open_prints_the_address_of_its_browser_and_ends_it_when_its_input_ends(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    written = io.BytesIO()
    made = started(monkeypatch, LISTENS, None)
    read: list[tuple[str, bool]] = []

    def ended() -> str:
        read.append((written.getvalue().decode().strip(), made[0][1].poll() is None))
        return ""

    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(written))
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(read=ended))
    monkeypatch.setattr(sys, "argv", [str(TOOL), "--open"])
    runpy.run_path(str(TOOL), run_name="__main__")
    killed = made[0][1].returncode != 0
    assert (read, killed) == ([("ws://127.0.0.1:9/x", True)], True)


@pytest.mark.skipif(sys.platform != "win32", reason="Edge")
@pytest.mark.timeout(30)
def test_what_a_shot_stores_in_its_page_the_next_shot_in_the_same_browser_does_not_see(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(shot, "MOCK", (sys.executable, "-c", ECHO))
    monkeypatch.setattr(shot, "EXPECT", 0.5)
    with opened() as (site, address):
        (tmp_path / "seed.json").write_text(json.dumps({"pc": site}), "utf-8")
        argv = [*options(tmp_path, "800x600"), "--browser", address]
        failing = [*argv, "--expect", "body=never"]
        codes = [asyncio.run(shot.shoot(each)) for each in (failing, [*argv, *STORED])]
    assert codes == [1, 0]


@pytest.mark.skipif(not INSTALLED, reason="Chrome or Edge")
@pytest.mark.timeout(90)
def test_fits_reads_a_real_page_and_names_the_control_and_the_box_it_cuts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(shot, "MOCK", (sys.executable, "-c", ECHO))
    monkeypatch.setitem(shot.STEPS, "--page", filled)
    sheet = '<div style="width: 380px; height: 99px"></div>'
    lines = f'<div class=column style="height: 50px">{sheet}</div>'
    whole = [
        sized(391, 845),
        at(0, 390, "button class=slides"),
        at(0, 390, "button class=nudges"),
        "<p class=spins></p>",
        at(0, 390, "button class=rises"),
        at(14, 404, "button class=settles"),
        at(-1, 391, "button", "top: 900px"),
        f'<div style="width: 9px">{at(20, 100, "button", "top: -50px")}</div>',
        at(0, 392, "button class=unseen"),
        at(0, 392, "div"),
        at(0, 392, "a"),
        held("strip", held("column", at(-318, -200))),
        held("belt", at(380, 500)),
        roll("class=column", 376, 377),
        roll('class="column unseen"', 300, 350),
        roll("class=strip", 300, 350),
        roll("", 300, 350),
        worded("left: -1px"),
        worded("left: -9px", "label", "b class=clip"),
        worded("left: -9px", "button class=unseen"),
        worded("left: -9px", "p"),
        lines,
    ]
    level = held("faint", at(-1.25, 99, "input id=Level type=range"))
    pane = roll('id=Pane class="Pill Lit On"', 250, 252)
    wide = '<div style="width: 321px; height: 9px"></div>'
    mute = at(50, 321.25, "button id=Mute class=Key") + at(-9, 9, "input")
    low = at(9, 99, "div id=Low", "top: 900px")
    link = at(-2, 9, 'a class=strip href="#"')
    ask = at(-2, 9, "dialog id=Ask open")
    past, narrow = "goes past the screen", "is narrower than what it holds"
    small = "is smaller than its text"
    key = f"button#Key.Lit {small}"
    shots = [
        ("phone", "390x844", "".join(whole), ""),
        ("phone", "390x844", sized(390, 846), f"p#Page {past}"),
        ("public", "390x844", sized(390, 846), ""),
        ("phone", "390x844", low + sized(392, 844), f"p#Page {past}"),
        ("phone", "390x844", sized(391, 844) + level, f"input#Level {past}"),
        (
            "pc",
            "320x640",
            held("strip", pane + roll("class=column", 250, 260)),
            f"div#Pane.Pill.Lit.On {narrow}",
        ),
        (
            "public",
            "320x640",
            wide + roll('class="column faint"', 200, 202) + mute,
            f"button#Mute.Key {past}, div.column.faint {narrow}",
        ),
        (
            "pc",
            "390x844",
            held("column", at(9, 392, "select disabled")),
            f"select {past}",
        ),
        ("pc", "390x844", at(9, 391.25, "textarea"), f"textarea {past}"),
        ("pc", "390x844", held("reel", f"<div>{link}</div>"), f"a.strip {past}"),
        ("pc", "390x844", held("clip", at(-2, 9, "div tabindex=0")), f"div {past}"),
        (
            "pc",
            "390x844",
            held("shut", at(-2, 9, 'div class="Pill Lit" tabindex=-1')),
            f"div.Pill.Lit {past}",
        ),
        ("pc", "390x844", ask + at(9, 392), f"dialog#Ask {past}"),
        ("pc", "390x844", worded("right: -2px", "button id=Key class=Lit"), key),
        (
            "pc",
            "390x844",
            lines + worded("top: -30px", "label"),
            f"div.column {narrow}, label {small}",
        ),
    ]
    with opened() as (site, address):
        for role, size, html, wrong in shots:
            ports = dict.fromkeys(["pc", "phone", "public"], "about:") | {role: site}
            (tmp_path / "seed.json").write_text(json.dumps(ports), "utf-8")
            argv = [*options(tmp_path, size)[:-2], "--role", role, "--browser", address]
            code = asyncio.run(shot.shoot([*argv, "--touch", "--page", html]))
            fits = f"FAIL fits {size}: {wrong}" if wrong else f"PASS fits {size}"
            said = capsys.readouterr().out.splitlines()[-2]
            assert (code, said) == (int(bool(wrong)), fits)
