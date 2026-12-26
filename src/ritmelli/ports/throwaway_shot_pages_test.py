import subprocess
import sys
import time
from pathlib import Path

import pytest

EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application")
TOOL = Path("tools/shot.py")
FILES = [f"tools/shot{each}_test.py" for each in ("_browser", "", "_keys", "_send")]
LONG = "each.effect.getComputedTiming().endTime >= 1000"
TIGHT = 'scrolls(each, "overflowY") && shown(each));'
SWAPS = {
    "the height is the window": (
        "height: page.scrollHeight",
        "height: innerHeight + 1",
    ),
    "the class list as an array": (
        "[name(each), ...each.classList]",
        "[name(each), each.classList.join('.')]",
    ),
    "only the last animation": ("getAnimations())", "getAnimations().slice(-1))"),
    "the right edge rounded": (
        "|| box.right > innerWidth + 1) &&",
        "|| Math.floor(box.right) > innerWidth + 1) &&",
    ),
    "the role is public": ('given["--role"], width', '"public", width'),
    "1, a shot with no step": ("width, height))", "width, height) or not steps)"),
    "2, the inline style": (
        TIGHT,
        '["auto", "scroll"].includes(each.style.overflowY) && shown(each));',
    ),
    "3, tabindex 0 only": ("[tabindex]", "[tabindex='0']"),
    "4, hidden as a strip": (
        '((scrolls(each, "overflowX")',
        '((["auto", "scroll", "hidden"].includes(getComputedStyle(each).overflowX)',
    ),
    "5, a long animation only": (
        "endTime !== Infinity",
        f"endTime !== Infinity && {LONG}",
    ),
    "6, classes only with an id": (
        '=> [name(each), ...each.classList].join(".")',
        '=> each.id ? [name(each), ...each.classList].join(".") : name(each)',
    ),
    "7, the box shown by its parent": (
        TIGHT,
        'scrolls(each, "overflowY") && shown(each.parentElement));',
    ),
}


def ran(files: list[str]) -> tuple[int, float, str]:
    start = time.monotonic()
    pytest_run = [sys.executable, "-m", "pytest", "-x", "-p", "no:cacheprovider"]
    done = subprocess.run(
        [*pytest_run, "-v", "--tb=short", "--durations=3", *files],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    return done.returncode, time.monotonic() - start, done.stdout + done.stderr


@pytest.mark.skipif(sys.platform != "win32", reason="Edge")
@pytest.mark.timeout(420)
def test_the_shot_pages_pass_five_times_in_edge_and_each_swap_fails(
    capfd: pytest.CaptureFixture[str],
) -> None:
    source = TOOL.read_bytes()
    text = source.decode("utf-8")
    codes: list[int] = []
    with capfd.disabled():
        versions = [each.name for each in EDGE.iterdir() if each.name[0].isdigit()]
        print("\nSHOT-PAGES Edge", versions)
        for turn in range(5):
            code, took, output = ran(FILES)
            codes.append(code)
            print(f"SHOT-PAGES round {turn + 1}: exit {code} in {took:.1f} s")
            print(output if code or not turn else output.splitlines()[-1])
        for name, (old, new) in SWAPS.items():
            assert text.count(old) == 1, (name, text.count(old))
            try:
                TOOL.write_bytes(text.replace(old, new).encode("utf-8"))
                code, took, output = ran(FILES[:2])
            finally:
                TOOL.write_bytes(source)
            failed = [each for each in output.splitlines() if each.startswith("E  ")]
            seen = "WinError" not in output and "1 failed" in output
            codes.append(int(code != 1 or not seen))
            print(f"SHOT-PAGES swap, {name}: exit {code} in {took:.1f} s", failed[:3])
    assert codes == [0] * 17
