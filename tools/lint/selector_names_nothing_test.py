import ast
from pathlib import Path

import pytest
import selector_names_nothing as rule
from run_test import read

LIVE = rule.MADE
SHEET = "ui/src/pieces/shelf/piece.css"
SCRIPT = "ui/src/pieces/mix/piece.js"
AREAS = """\
const AREAS = { turntable: ["deck", "visor"], receiver: ["mix", "effects"] };
for (const [name, inside] of Object.entries(AREAS)) {
"""
COLUMNS = 'const column = area("column", area("hero-place", ...pick(HERO)), tabs);\n'
METERS = """\
  const art = root.closest(".receiver") ? () => pixel.paint(root, mixer(root)) : () => {};
  if (root.closest(".receiver")) dressMeters(root, LEVELS.map((key) => t(`mix.meter.${key}`)));
"""
PLATED = 'Object.assign(document.createElement("div"), { className: "plate" });\n'
BRAND = """\
const MARKUP = `<span class="brand"><b>RITMELLI</b><span data-text="mix.plate"></span></span>`;
const plate = /** @type {HTMLElement} */ (root.querySelector(".automatic"));
own.texts.push({ glyphs: marks, color, second, plate: 0, from, to, framed: false });
"""
TITLES = """\
#shelf > h2, #shelf > .plate > h2, #shelf section > h2 { margin: 0; }
  .desk #shelf > h2, .desk #shelf > .plate > h2 {
"""
BEFORE = {"#1627": AREAS, "#1702": PLATED}
AFTER = {"#1627": COLUMNS + METERS, "#1702": BRAND}
READERS = {"#1627": (SCRIPT, METERS), "#1702": (SHEET, TITLES)}
MADE = [
    '<body>\n<main id="app"></main>',
    "const AREAS = { wall: [] };\nObject.entries(AREAS).map(area);",
    "const ICONS = { heart: HEART };\nObject.keys(ICONS).map(area);",
    """\
place("low wide-row");
place('pane');
Object.assign(row, { id: `pane-${name}`, className: `is-${name}` });
const shown = name + "-row";
const list = `<ul>${all.map((x) => `<li class="${x ? 'on' : 'off'}" data-at>`).join("")}</ul>`;
li.dataset.dropTarget = "";
Object.assign(li.dataset, { video, cutTitle: title });
""",
]
NAMED = """\
#app.wall.heart { margin: 0; }
#low.wide-row { margin: 0; }
#pane.pane { margin: 0; }
#pane-queue.is-open { margin: 0; }
#mix-row.mix-row { margin: 0; }
.on.off[data-at] { margin: 0; }
[data-drop-target][data-video][data-cut-title] { margin: 0; }
"""
CLASSES = """\
const buttons = `<div class="buttons">`;
Object.assign(row, { className: "buttons" });
row.className = "buttons";
row.classList.add("buttons");
"""
SEARCHES = """\
// area("gone"), root.querySelector(".gone")
if (!document.getElementById("gone")) { throw new Error("gone"); }
if (place.gone) { place.append(list); }
root.querySelector(/** @type {string} */ '.desk [data-gone="a.b"]');
root.querySelectorAll(`.desk, .wide-${name.slice(1)}
  .gone`);
at.closest(`[data-open="${name.slice(1)}"] .gone`) ?? at.matches(".gone");
"""
RULES = """\
/* .gone { }
*/ .desk[data-open="a.gone"],
#gone:not(.gone) { mask: url(http://a.b/c.svg); } .gone { color: #fade00 }
@media (width > 99.98px) { .gone { color: #fade00; .gone { inset: 0; } } }
@keyframes wide { 12.5% { inset: 0; } }
"""


def flagged(
    patch: pytest.MonkeyPatch, page: list[str], path: str, source: str
) -> list[tuple[int, str]]:
    places = 'const PLACES = ["desk", "shelf", "data-open"];\n'
    patch.setattr(rule, "MADE", rule.made([places, *page]))
    return rule.check(Path(path), ast.parse(""), source)


def said(*found: tuple[int, str]) -> list[tuple[int, str]]:
    return [(line, rule.MESSAGE.format(name)) for line, name in found]


def test_it_flags_each_occurrence_once_nothing_makes_the_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prs = READERS.items()
    before = {pr: flagged(monkeypatch, [BEFORE[pr]], *where) for pr, where in prs}
    after = {pr: flagged(monkeypatch, [AFTER[pr]], *where) for pr, where in prs}
    assert before == {"#1627": [], "#1702": []}
    receiver, plate = [(1, "receiver"), (2, "receiver")], [(1, "plate"), (2, "plate")]
    assert after == {"#1627": said(*receiver), "#1702": said(*plate)}


def test_each_way_the_page_makes_a_name_is_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    unmade = [line for line, _ in flagged(monkeypatch, [], SHEET, NAMED)]
    assert unmade == [1, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 6, 7, 7, 7]
    assert flagged(monkeypatch, MADE, SHEET, NAMED) == []


def test_a_class_makes_no_id(monkeypatch: pytest.MonkeyPatch) -> None:
    css = "#buttons, .buttons { margin: 0; }"
    assert flagged(monkeypatch, [CLASSES], SHEET, css) == said((1, "#buttons"))


def test_each_search_is_read_and_makes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    found = flagged(monkeypatch, [SEARCHES], SCRIPT, SEARCHES)
    lines = [(2, "#gone"), (4, "data-gone"), (6, "gone"), (7, "gone"), (7, "gone")]
    assert found == said(*lines)


def test_each_selector_of_a_sheet_is_read_and_no_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lines = [(3, "#gone"), (3, "gone"), (3, "gone"), (4, "gone"), (4, "gone")]
    assert flagged(monkeypatch, [], SHEET, RULES) == said(*lines)


def test_it_reads_the_sheets_and_the_scripts_of_this_repo(tmp_path: Path) -> None:
    others = ("ui/src/pieces/shelf/texts.toml", "ui/shots/page.css")
    assert read(rule.FILES, tmp_path, (SCRIPT, SHEET, *others)) == [SCRIPT, SHEET]
    assert LIVE.fullmatch("#app")
    assert LIVE.fullmatch("desk")
    assert not LIVE.fullmatch("gone")
