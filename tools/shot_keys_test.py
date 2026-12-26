from pathlib import Path
from types import SimpleNamespace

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
PASS --expect-style #probe:focus:outline-style=solid
PASS fits 1366x768
PASS texts
"""


def styled(*args: str) -> str:
    return shot.LATER.format(shot.called(shot.STYLED, *args))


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
    answers = {READY: True, PAD: [100.5, 20.0], focus: True} | FLAT
    steps = "--key Tab --key Escape --key Space --key 1 --drag #probe-pad:40".split()
    steps += "--key End --key PageDown".split()
    steps += ["--media", "prefers-reduced-motion=reduce"]
    steps += ["--expect-style", "#probe:focus:outline-style=solid"]
    code, _, asked = shoot(
        monkeypatch, answers, options(tmp_path, "1366x768") + steps, None
    )
    assert (code, capsys.readouterr().out) == (0, SAID)
    feature = {"name": "prefers-reduced-motion", "value": "reduce"}
    assert asked[7:-3] == [
        *keyed("Tab", "Tab", 9),
        *keyed("Escape", "Escape", 27),
        *keyed(" ", "Space", 32),
        *keyed("1", "Digit1", 49),
        evaluated(PAD),
        moused("mousePressed", 100.5),
        moused("mouseMoved", 140.5),
        moused("mouseReleased", 140.5),
        *keyed("End", "End", 35),
        *keyed("PageDown", "PageDown", 34),
        ("Emulation.setEmulatedMedia", {"features": [feature]}, "s"),
        evaluated(focus),
    ]


@pytest.mark.timeout(10)
def test_touches_then_offline_ends_the_mock_and_a_style_that_differs_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    clock = iter([0.0, 0.0, 0.0, 0.0, 5.0])
    monkeypatch.setattr(shot, "time", SimpleNamespace(monotonic=clock.__next__))
    offset = styled("#probe", "outline-offset", "3px")
    answers = {READY: True, PAD: [100.5, 20.0], offset: False} | FLAT
    steps = "--touch --drag #probe-pad:-40 --offline".split()
    style = ["--expect-style", "#probe:outline-offset=3px"]
    code, _, asked = shoot(
        monkeypatch, answers, options(tmp_path, "1366x768") + steps + style, None
    )
    said = "PASS --touch\nPASS --drag #probe-pad:-40\nPASS --offline\n"
    failed = (
        "FAIL --expect-style #probe:outline-offset=3px\nPASS fits 1366x768\n"
        "PASS texts\n"
    )
    assert (code, capsys.readouterr().out) == (
        1,
        f"PASS browser\nPASS ready\n{said}{failed}",
    )
    assert asked[7:-3] == [
        ("Emulation.setTouchEmulationEnabled", {"enabled": True}, "s"),
        evaluated(PAD),
        touched("touchStart", 100.5),
        touched("touchMove", 60.5),
        touched("touchEnd"),
        evaluated(offset),
    ]


@pytest.mark.timeout(10)
def test_a_browser_that_writes_more_than_its_pipe_holds_after_its_address_is_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    spoke = tmp_path / "spoke"
    monkeypatch.setattr(shot_test, "UP", LOUD.replace("SPOKE", repr(str(spoke))))
    monkeypatch.setattr(shot, "READY", 3.0)
    answers = {READY: spoke.exists} | FLAT
    code, _, _ = shoot(monkeypatch, answers, options(tmp_path, "1366x768"), None)
    said = "PASS browser\nPASS ready\nPASS fits 1366x768\nPASS texts\n"
    assert (tmp_path / "shot.png").exists()
    assert (code, capsys.readouterr().out) == (0, said)
