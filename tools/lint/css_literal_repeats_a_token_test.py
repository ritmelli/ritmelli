import ast
from pathlib import Path

import css_literal_repeats_a_token as rule
import pytest

REPO = Path(__file__).parents[2]
LIVE = rule.TOKENS
MOLD = (
    "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg'"
    " width='28' height='33'%3E%3C/svg%3E\")"
)
SPRING = "cubic-bezier(.22, 1, .36, 1)"
LIFT = "0 12px 0 rgb(0 0 0 / 35%)"
SCREW = "#3B3029 0 1.6px, #8E8475 1.7px 2.2px"
BASE = f""":root {{
  --rosewood: #2A1812;
  --ink: #2a1812;
  --ink-2: #5C4A3C;
  --outline: #1A0B04;
  --ivory: #EEE3CF;
  --signal: #F2735E;
  --vinyl: #17110F;
  --screw: {SCREW};
  --shade: rgba(42, 24, 18, .5);
  /* A path from the root: Edge resolves a url() of a custom property against the sheet that reads it, not this one. */
  --mold-case: {MOLD};
}}
#notice .lamp {{ --shade: #2A1812; }}
"""
GLASS = f""":root {{
  --ok: rgb(74 222 128);
  --spring: {SPRING};
  --lift: {LIFT};
  --drop: 0 2px 0 rgb(0 0 0 / 35%);
}}
"""
SHEETS = {"ui/src/base.css": BASE, "ui/src/pieces/glass.css": GLASS}
TOKENS = {
    0x2A1812: "var(--rosewood) of ui/src/base.css or var(--ink) of ui/src/base.css",
    0x5C4A3C: "var(--ink-2) of ui/src/base.css",
    0x1A0B04: "var(--outline) of ui/src/base.css",
    0xEEE3CF: "var(--ivory) of ui/src/base.css",
    0xF2735E: "var(--signal) of ui/src/base.css",
    0x17110F: "var(--vinyl) of ui/src/base.css",
    SCREW: "var(--screw) of ui/src/base.css",
    MOLD: "var(--mold-case) of ui/src/base.css",
    0x4ADE80: "var(--ok) of ui/src/pieces/glass.css",
    SPRING: "var(--spring) of ui/src/pieces/glass.css",
    LIFT: "var(--lift) of ui/src/pieces/glass.css",
}
DECK = r"""#deck:has(> canvas[data-drawn]) .save .ring { background: conic-gradient(var(--amber) var(--p), rgba(42, 24, 18, .25) 0); }
"""
SHELF = r"""  background: radial-gradient(circle at 35% 35%, #FFD1C6, var(--signal) 55%, #9B2F20); box-shadow: 0 0 10px 2px rgba(242, 115, 94, .5);
}
#shelf .download .error { font-size: .8125rem; line-height: 1.3; overflow-wrap: anywhere; }
#shelf .retry {
  justify-self: start; min-height: 2rem; padding: 0; border: 0; background: none; font-size: .8125rem;
  text-decoration: underline; text-decoration-color: rgba(238, 227, 207, .4); text-underline-offset: 3px;
"""
CASE = r""":root {
  --case-shadow: inset 0 0 0 2px #1A0B04, inset 2px 2px 0 2px rgba(255,255,255,.7), inset -2px -2px 0 2px rgba(42,24,18,.14);
}
"""
DOT = r"""  flex: none; width: 7px; height: 7px; border-radius: 50%; background: #4ADE80; box-shadow: 0 0 8px rgb(74 222 128 / 75%);
"""
PANEL = f"  border-image: {MOLD};"
DROPLET = f"  transition: transform .2s {SPRING};"
OCCURRENCES = {
    "#1060": ("ui/src/pieces/deck/piece.css", 52, DECK, [52]),
    "#1070": ("ui/src/pieces/shelf/piece.css", 78, SHELF, [78, 83]),
    "#1343": ("ui/src/base.css", 26, CASE, [27, 27]),
    "#1421": ("ui/src/pieces/shelf/piece.css", 139, PANEL, [139]),
    "#1693": ("ui/src/pieces/pairing/screen.css", 20, DOT, [20, 20]),
    "#1670": ("ui/src/pieces/mix/piece.css", 40, DROPLET, [40]),
}
FIXED = r"""#deck:has(> canvas[data-drawn]) .save .ring { background: conic-gradient(var(--amber) var(--p), color-mix(in srgb, var(--ink) 25%, transparent) 0); }
  background: radial-gradient(circle at 35% 35%, #FFD1C6, var(--signal) 55%, #9B2F20); box-shadow: 0 0 10px 2px color-mix(in srgb, var(--signal) 50%, transparent);
  box-shadow: inset 0 0 0 2px var(--outline), inset -2px -2px 0 2px color-mix(in srgb, var(--ink) 14%, transparent);
  border-image: var(--mold-case);
  background: var(--ok); box-shadow: 0 0 8px color-mix(in srgb, var(--ok) 75%, transparent);
  transition: transform .2s var(--spring);
"""
FORMS = r"""#bar .sub { color: #5c4a3c; }
#queue dialog::backdrop { background: rgb(23 17 15 / 60%); }
  background: rgba(255,240,220,.04); border: 1px solid rgba(238,227,207,.28); font-weight: 500;
:root { --shade: rgba(23, 17, 15, .72); }
"""
WANTED = [
    (1, "#5c4a3c repeats var(--ink-2)"),
    (2, "rgb(23 17 15 / 60%) repeats var(--vinyl)"),
    (3, "rgba(238,227,207,.28) repeats var(--ivory)"),
    (4, "rgba(23, 17, 15, .72) repeats var(--vinyl)"),
]


@pytest.fixture(autouse=True)
def tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rule, "TOKENS", TOKENS)


def flagged(path: str, first: int, css: str) -> list[tuple[int, str]]:
    return rule.check(Path(path), ast.parse(""), "\n" * (first - 1) + css)


def test_it_flags_each_occurrence() -> None:
    found = {pr: [n for n, _ in flagged(*case[:3])] for pr, case in OCCURRENCES.items()}
    assert found == {pr: case[3] for pr, case in OCCURRENCES.items()}


def test_the_message_names_each_token_and_its_sheet() -> None:
    color = (
        "rgba(42, 24, 18, .25) repeats var(--rosewood) of ui/src/base.css or"
        " var(--ink) of ui/src/base.css. Write the var(), and for an alpha of N%,"
        " color-mix(in srgb, var(--name) N%, transparent)."
    )
    copy = (
        "the whole value repeats var(--spring) of ui/src/pieces/glass.css."
        " Write the var()."
    )
    found = [flagged(*OCCURRENCES[pr][:3]) for pr in ("#1060", "#1670")]
    assert [text for each in found for _, text in each] == [color, copy]


def test_the_var_and_a_color_of_no_token_pass() -> None:
    assert flagged("ui/src/pieces/deck/piece.css", 1, FIXED) == []


def test_a_token_color_in_any_form_is_flagged() -> None:
    found = flagged("ui/src/pieces/bar/piece.css", 1, FORMS)
    assert [(line, text.partition(" of ")[0]) for line, text in found] == WANTED


def test_only_a_token_of_the_root_of_a_sheet_is_its_own() -> None:
    paths = ["ui/src/base.css", "ui/src/layouts/top.css"]
    lines = [[line for line, _ in flagged(path, 1, BASE)] for path in paths]
    assert lines == [[10, 14], [2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 14]]


def test_the_root_of_each_sheet_gives_its_tokens() -> None:
    named = {s for name in LIVE.values() for s in rule.SHEETS if f" of {s}" in name}
    assert {REPO / sheet for sheet in rule.SHEETS} <= set(REPO.glob(rule.FILES))
    assert named == set(rule.SHEETS)
    assert rule.tokens(SHEETS) == TOKENS
