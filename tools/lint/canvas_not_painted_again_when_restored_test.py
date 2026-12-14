import ast
from pathlib import Path

import canvas_not_painted_again_when_restored as rule
import pytest

CABLES = """\
  const canvas = document.createElement("canvas");
  canvas.className = "cables";
  canvas.setAttribute("aria-hidden", "true");
  canvas.style.cssText = CANVAS;
  stage.append(canvas);
"""
LABEL = """\
  const labelCanvas = Object.assign(document.createElement("canvas"), { hidden: true });
  labelCanvas.setAttribute("aria-hidden", "true");
  labelCanvas.style.cssText = LABEL_CANVAS;
  host.prepend(labelCanvas);
  labelCanvas.after(printedPlate);
"""
CASES = {
    "#1403": ("ui/src/pixel/sheets/cables.js", 134, CABLES, "canvas"),
    "#1522": ("ui/src/pixel/sheets/deck.js", 1615, LABEL, "labelCanvas"),
}
METERS = """\
    const face = Object.assign(document.createElement("canvas"), { className: "vu-face" });
    const needle = Object.assign(document.createElement("canvas"), { className: "vu-needle" });
    meter.append(face, needle);
    face.addEventListener("contextrestored", () => {
    needle.addEventListener("contextrestored", () => {
"""
BOARD = """\
    const felt = document.createElement("canvas");
    felt.setAttribute("aria-hidden", "true");
    felt.style.cssText = FELT_CANVAS;
    const cables = document.createElement("canvas");
      if (felt.parentElement !== half) half.prepend(felt);
      if (cables.parentElement !== half) half.append(cables);
    felt.addEventListener("contextrestored", draw);
    cables.addEventListener("contextrestored", draw);
"""
STOMPBOX = """\
  const canvas = document.createElement("canvas");
  canvas.addEventListener("contextrestored", () => painted && pen.putImageData(painted[1], 0, 0));
      else if (canvas.parentElement !== button) art.after(canvas);
"""
TODAY = {
    "ui/src/pieces/mix/vu.js": (152, METERS, [152, 153]),
    "ui/src/pixel/sheets/board.js": (721, BOARD, [721, 724]),
    "ui/src/pixel/sheets/stompboxes.js": (1343, STOMPBOX, [1343]),
}
LISTENER = '.addEventListener("contextrestored"'
WAYS = """\
const a = document.createElement("canvas");
const b = document.createElement("canvas");
const c = document.createElement("canvas");
host.before(a);
host.appendChild(b);
old.replaceWith(c);
"""
OFF_THE_PAGE = """\
      const canvas = Object.assign(document.createElement("canvas"), { width: SIDE, height: SIDE });
      const pen = /** @type {CanvasRenderingContext2D} */ (canvas.getContext("2d"));
  box.append(image);
const square = (size) => Object.assign(document.createElement("canvas"), { width: size, height: size });
  const big = square(4 * size), half = square(2 * size), plain = square(size);
"""


def flagged(first: int, source: str) -> list[int]:
    found = rule.check(Path("ui/src/a.js"), ast.parse(""), "\n" * (first - 1) + source)
    return [line for line, _ in found]


@pytest.mark.parametrize("pr", CASES)
def test_it_flags_each_occurrence_where_it_makes_the_canvas(
    pr: str, tmp_path: Path
) -> None:
    path, first, source, name = CASES[pr]
    (tmp_path / path).parent.mkdir(parents=True)
    (tmp_path / path).touch()
    assert tmp_path / path in tmp_path.glob(rule.FILES)
    found = rule.check(Path(path), ast.parse(""), "\n" * (first - 1) + source)
    assert found == [(first, rule.MESSAGE.format(name))]


def test_the_canvases_of_today_pass_with_their_listener_and_fail_without() -> None:
    heard = {path: flagged(first, source) for path, (first, source, _) in TODAY.items()}
    deaf = {
        path: flagged(first, source.replace(LISTENER, ""))
        for path, (first, source, _) in TODAY.items()
    }
    assert heard == {path: [] for path in TODAY}
    assert deaf == {path: lines for path, (_, _, lines) in TODAY.items()}


def test_a_canvas_put_on_the_page_another_way_is_flagged() -> None:
    assert flagged(1, WAYS) == [1, 2, 3]


def test_a_canvas_kept_off_the_page_passes() -> None:
    assert flagged(1, OFF_THE_PAGE) == []
