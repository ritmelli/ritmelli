import asyncio
import json
import os
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import ANY, Mock, call

import pytest
import shot
import shot_test
from shot_test import (
    FITS,
    MISSING,
    NO_MISSING,
    READY,
    Asked,
    evaluated,
    options,
    shoot,
)

PAD = shot.called(shot.CENTER, "#probe-pad")
LANDS = {READY: True, PAD: [100.5, 20.0], shot.LANDED: True}
FLAT = {
    FITS: {"width": 1366, "height": 768, "past": "", "top": "", "cut": ""},
    MISSING: NO_MISSING,
}
LOUD = """import sys, time
sys.stderr.write("DevTools listening on ws://127.0.0.1:{}/x\\n")
sys.stderr.flush()
sys.stderr.buffer.write(bytes(1 << 20))
sys.stderr.flush()
open(SPOKE, "w").close()
time.sleep(30)"""
SAID = """PASS browser
PASS ready
PASS --key Tab
PASS --key Escape
PASS --key Space
PASS --key 1
PASS --drag #probe-pad:40
PASS --key End
PASS --key PageDown
PASS --media prefers-reduced-motion=reduce
PASS --media forced-colors=active
PASS --expect-style #probe:focus:outline-style=solid
PASS fits 1366x768
PASS texts
"""
MOVING_PAGE = """const [center, landed, pages] = process.argv.slice(1);
let now, page, scrolled, heard;
const top = () => scrolled ? page.tops[Math.min(now / 50, page.tops.length - 1)] : 5000;
const drawn = (at) => ({
  at,
  scrollIntoView: ({ block }) => { scrolled = at === now && block === "center" && now >= (page.room ?? 0); },
  getBoundingClientRect: () => ({ x: 100, y: at === now ? top() : 0, width: 1, height: 40 }),
  contains: (other) => at === now && other.at === now,
});
Object.defineProperty(globalThis, "performance", { value: { now: () => now } });
Object.assign(globalThis, {
  setTimeout: (done, ms) => { now += ms; queueMicrotask(done); },
  addEventListener: (kind, hear, { capture, once }) => { if (capture && once) heard.push({ [kind]: hear }); },
  document: {
    querySelector: () => (page.tops ? drawn(now) : null),
    elementFromPoint: (x, y) => drawn(!page.covered && x === 100.5 && y === top() + 20 ? now : -1),
  },
});
const seen = [];
for (page of JSON.parse(pages)) {
  [now, scrolled, heard] = [0, false, []];
  const point = await eval(center);
  const took = now;
  now += 50;
  if (page.press === "gone") delete page.tops;
  if (page.press) heard[0].pointerdown({ target: drawn(page.press === "on" ? now : -1) });
  seen.push([point, took, heard.length, eval(landed)]);
}
console.log(JSON.stringify(seen));
"""


def styled(*args: str) -> str:
    return shot.LATER.format(shot.called(shot.STYLED, *args))


def matched(query: str) -> str:
    return shot.called(shot.MATCHES, query)


def keyed(key: str, code: str, number: int) -> list[Asked]:
    return [
        (
            "Input.dispatchKeyEvent",
            {"type": kind, "key": key, "code": code, "windowsVirtualKeyCode": number},
            "s",
        )
        for kind in ("keyDown", "keyUp")
    ]


def moused(kind: str, x: float) -> Asked:
    said = {"type": kind, "x": x, "y": 20.0, "button": "left", "clickCount": 1}
    return "Input.dispatchMouseEvent", said, "s"


def touched(kind: str, *xs: float) -> Asked:
    said = {"type": kind, "touchPoints": [{"x": x, "y": 20.0} for x in xs]}
    return "Input.dispatchTouchEvent", said, "s"


@pytest.mark.timeout(10)
def test_keys_a_mouse_drag_the_media_and_a_style_reach_the_page_in_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    focus = styled("#probe:focus", "outline-style", "solid")
    queries = ["(prefers-reduced-motion: reduce)", "(forced-colors: active)"]
    media = [*map(matched, queries)]
    answers = LANDS | dict.fromkeys([focus, *media], True) | FLAT
    steps = "--key Tab --key Escape --key Space --key 1 --drag #probe-pad:40".split()
    steps += "--key End --key PageDown".split()
    steps += ["--media", "prefers-reduced-motion=reduce"]
    steps += ["--media", "forced-colors=active"]
    steps += ["--expect-style", "#probe:focus:outline-style=solid"]
    code, _, asked = shoot(
        monkeypatch, answers, options(tmp_path, "1366x768") + steps, None
    )
    assert (code, capsys.readouterr().out) == (0, SAID)
    still = {"name": "prefers-reduced-motion", "value": "reduce"}
    forced = {"name": "forced-colors", "value": "active"}
    assert asked[9:-3] == [
        *keyed("Tab", "Tab", 9),
        *keyed("Escape", "Escape", 27),
        *keyed(" ", "Space", 32),
        *keyed("1", "Digit1", 49),
        evaluated(PAD),
        moused("mousePressed", 100.5),
        evaluated(shot.LANDED),
        moused("mouseMoved", 140.5),
        moused("mouseReleased", 140.5),
        *keyed("End", "End", 35),
        *keyed("PageDown", "PageDown", 34),
        ("Emulation.setEmulatedMedia", {"features": [still]}, "s"),
        evaluated(media[0]),
        ("Emulation.setEmulatedMedia", {"features": [still, forced]}, "s"),
        evaluated(media[1]),
        evaluated(focus),
    ]


@pytest.mark.timeout(10)
def test_touches_then_offline_ends_the_mock_and_a_style_that_differs_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    clock = iter([0.0, 0.0, 0.0, 0.0, 5.0])
    monkeypatch.setattr(shot, "time", SimpleNamespace(monotonic=clock.__next__))
    offset = styled("#probe", "outline-offset", "3px")
    hover = {"name": "hover", "value": "hover"}
    answers = LANDS | {offset: False} | FLAT
    steps = "--touch --drag #probe-pad:-40 --offline --media hover=hover".split()
    style = ["--expect-style", "#probe:outline-offset=3px"]
    waits = Mock(wraps=asyncio.to_thread)
    monkeypatch.setattr(asyncio, "to_thread", waits)
    code, _, asked = shoot(
        monkeypatch, answers, options(tmp_path, "1366x768") + steps + style, None
    )
    said = "PASS --touch\nPASS --drag #probe-pad:-40\nPASS --offline\n"
    failed = (
        "FAIL --media hover=hover\nFAIL --expect-style #probe:outline-offset=3px\n"
        "PASS fits 1366x768\nPASS texts\n"
    )
    assert (code, capsys.readouterr().out) == (
        1,
        f"PASS browser\nPASS ready\n{said}{failed}",
    )
    assert waits.mock_calls == [call(ANY, shot.ANSWER)]
    assert asked[9:-3] == [
        ("Emulation.setTouchEmulationEnabled", {"enabled": True}, "s"),
        evaluated(PAD),
        touched("touchStart", 100.5),
        evaluated(shot.LANDED),
        touched("touchMove", 60.5),
        touched("touchEnd"),
        ("Emulation.setEmulatedMedia", {"features": [hover]}, "s"),
        evaluated(matched("(hover: hover)")),
        evaluated(offset),
    ]


@pytest.mark.timeout(10)
def test_a_press_that_lands_off_its_element_fails_and_still_lets_the_button_go(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = [*options(tmp_path, "1366x768"), "--drag", "#probe-pad:40"]
    answers = LANDS | {shot.LANDED: False} | FLAT
    code, _, asked = shoot(monkeypatch, answers, argv, None)
    said = "FAIL --drag #probe-pad:40\nPASS fits 1366x768\nPASS texts\n"
    assert (code, capsys.readouterr().out) == (1, f"PASS browser\nPASS ready\n{said}")
    assert asked[9:-3] == [
        evaluated(PAD),
        moused("mousePressed", 100.5),
        evaluated(shot.LANDED),
        moused("mouseMoved", 140.5),
        moused("mouseReleased", 140.5),
    ]


@pytest.mark.timeout(5)
def test_a_press_waits_for_a_page_that_moves_or_redraws_and_hears_where_it_lands() -> (
    None
):
    pages = [
        {"tops": [20], "press": "on"},
        {"tops": [110], "room": 50},
        {"tops": [20], "press": "gone"},
        {"tops": [*range(40)], "press": "off"},
        {"tops": [20], "covered": True},
        {},
    ]
    page = [MOVING_PAGE, PAD, shot.LANDED, json.dumps(pages)]
    node = ["node", "--input-type=module", "-e", *page]
    ran = subprocess.run(node, capture_output=True, encoding="utf-8", check=True)
    assert json.loads(ran.stdout) == [
        [[100.5, 40], 50, 1, True],
        [[100.5, 130], 100, 1, False],
        [[100.5, 40], 50, 1, None],
        [[100.5, 40], 1000, 1, False],
        [False, 50, 0, False],
        [False, 50, 0, False],
    ]


@pytest.mark.timeout(10)
def test_a_browser_that_writes_more_than_its_pipe_holds_after_its_address_is_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    spoke = tmp_path / "spoke"
    monkeypatch.setattr(shot_test, "UP", LOUD.replace("SPOKE", repr(str(spoke))))
    monkeypatch.setattr(shot, "LOAD", 3.0)
    answers = {READY: spoke.exists} | FLAT
    code, _, _ = shoot(monkeypatch, answers, options(tmp_path, "1366x768"), None)
    said = "PASS browser\nPASS ready\nPASS fits 1366x768\nPASS texts\n"
    assert (tmp_path / "shot.png").exists()
    assert (code, capsys.readouterr().out) == (0, said)


@pytest.mark.timeout(10)
def test_a_browser_that_writes_to_its_profile_as_it_is_deleted_fails_no_shot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    late: list[Path] = []
    rmdir = os.rmdir

    def written_first(path: str, **options: Any) -> None:
        late.append(Path(path, "late"))
        late[-1].touch()
        rmdir(path, **options)

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    answers = {READY: True} | FLAT
    with monkeypatch.context() as patch:
        patch.setattr(os, "rmdir", written_first)
        code, _, _ = shoot(patch, answers, options(tmp_path, "1366x768"), None)
    said = "PASS browser\nPASS ready\nPASS fits 1366x768\nPASS texts\n"
    assert (code, capsys.readouterr().out) == (0, said)
    assert [each.exists() for each in late] == [True]
