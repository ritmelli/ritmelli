import ast
from pathlib import Path

import canvas_not_painted_again_when_restored as rule
import pytest
from run_test import read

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
    needle.addEventListener("contextrestored", () => {
    face.addEventListener("contextrestored", () => {
"""
STOMPBOX = """\
  const canvas = document.createElement("canvas");
  canvas.addEventListener("contextrestored", () => painted && pen.putImageData(painted[1], 0, 0));
      else if (canvas.parentElement !== button) art.after(canvas);
"""
TODAY = {
    "ui/src/pieces/mix/vu.js": (152, METERS, [153]),
    "ui/src/pixel/sheets/stompboxes.js": (1343, STOMPBOX, [1343]),
}
LISTENER = '.addEventListener("contextrestored"'
WAYS = """\
const a = document.createElement("canvas");
const b = document.createElement("canvas");
const c = document.createElement("canvas");
const d = document.createElement("canvas");
const e = document.createElement("canvas");
const plate = Object.assign(document.createElement("div"), { className: "plate" });
host.before(a);
host.appendChild(b);
old.replaceWith(c);
old.replaceChildren(d);
host.append(e, plate);
a.addEventListener("pointerdown", pick);
e.oncontextrestored = draw;
"""
OFF_THE_PAGE = """\
      const canvas = Object.assign(document.createElement("canvas"), { width: SIDE, height: SIDE });
  box.append(image);
"""


def flagged(first: int, source: str) -> list[int]:
    found = rule.check(Path("ui/src/a.js"), ast.parse(""), "\n" * (first - 1) + source)
    return [line for line, _ in found]


@pytest.mark.parametrize("pr", CASES)
def test_it_flags_each_occurrence_where_it_makes_the_canvas(pr: str) -> None:
    path, first, source, name = CASES[pr]
    found = rule.check(Path(path), ast.parse(""), "\n" * (first - 1) + source)
    assert found == [(first, rule.MESSAGE.format(name))]
    assert flagged(first, f"{source}{name}{LISTENER}, draw);\n") == []


def test_the_canvases_of_today_pass_with_their_listener_and_fail_without() -> None:
    heard = {path: flagged(first, source) for path, (first, source, _) in TODAY.items()}
    deaf = {
        path: flagged(first, source.replace(LISTENER, "", 1))
        for path, (first, source, _) in TODAY.items()
    }
    assert heard == {path: [] for path in TODAY}
    assert deaf == {path: lines for path, (_, _, lines) in TODAY.items()}


def test_a_canvas_put_on_the_page_another_way_is_flagged_unless_it_listens() -> None:
    assert flagged(1, WAYS) == [1, 2, 3, 4]


def test_a_canvas_kept_off_the_page_passes() -> None:
    assert flagged(1, OFF_THE_PAGE) == []


def test_it_reads_the_pieces_and_the_sheets_and_no_script_outside_src(
    tmp_path: Path,
) -> None:
    wanted = sorted([*TODAY, *(path for path, *_ in CASES.values())])
    assert read(rule.FILES, tmp_path, (*wanted, "ui/eslint.config.js")) == wanted
