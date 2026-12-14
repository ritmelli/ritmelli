import ast
from pathlib import Path
from unittest import mock

import clean_merge_keeps_both_copies_of_a_line as rule
import pytest

BASE = "ui/src/base.css"
TOP = "ui/src/layouts/top.css"
DECK = "ui/src/pieces/deck/piece.css"
GLASS = "ui/src/pieces/glass.css"
AMBIENT = "ui/src/pieces/ambient/piece.css"
BRUSHED = (
    "  --brushed: repeating-linear-gradient(90deg, rgba(255, 255, 255, .07) 0 1px,"
    " rgba(60, 40, 20, .045) 1px 2px, rgba(255, 255, 255, 0) 2px 3px);"
)
TOP_NOTE = (
    "/* The top of v0.7.0. Each key is a plate of brushed aluminium screwed at its"
    " four corners, with its name in dark ink,"
)
PRESS_NOTE = (
    "/* A pressed key sinks, under a finger from the touch, by the class that"
    " pieces/press.js puts, since a phone gives"
)
PRESS_NOTE_END = (
    "   :active late. A layer keeps its old top under the pointer, so a press on"
    " its top edge still clicks it. */"
)
FONT = '@font-face {{ font-family: "Archivo"; src: url(fonts/Archivo-{}.woff2); }}'
THUMB = "  #deck:not(.desk *) .bar { --thumb-width: 24px; }"
OCCURRENCES = {
    "#1358": {
        BASE: {5: ":root {", 24: BRUSHED},
        TOP: {
            1: TOP_NOTE,
            5: "   one line that imports this file. */",
            6: ":root {",
            8: BRUSHED,
            25: PRESS_NOTE,
            26: PRESS_NOTE_END,
        },
    },
    "#1411": {BASE: {5: ":root {", 24: BRUSHED, 33: BRUSHED}},
}
WANTED = {
    "#1358": [(BASE, 24, f"{TOP}:8"), (TOP, 8, f"{BASE}:24")],
    "#1411": [(BASE, 33, "line 24")],
}
FORMS = {
    DECK: {
        1: "@media (width < 600px) {",
        2: "  #deck .bar { gap: 0 4px; }",
        3: "  #deck  .bar { gap:  0  4px }",
        4: "}",
        5: '#deck .bar { content: "· "; }',
        6: '#deck .bar { content: "·"; }',
    }
}
TODAY = {
    BASE: {
        2: FONT.format("vietnamese"),
        3: FONT.format("latin-ext"),
    },
    DECK: {
        77: "@supports selector(::-webkit-slider-thumb) {",
        78: THUMB,
        91: "}",
        95: "@supports selector(::-moz-range-thumb) {",
        96: THUMB,
    },
}
DOT = ':root { --dot: "· "; }'
ORDER = {BASE: {1: DOT}, GLASS: {1: DOT}, AMBIENT: {1: DOT}}
FIRST = {BASE: AMBIENT, GLASS: BASE, AMBIENT: BASE}


def plant(root: Path, sheets: dict[str, dict[int, str]]) -> dict[str, str]:
    texts: dict[str, str] = {}
    for where, lines in sheets.items():
        text = "".join(f"{lines.get(n, '')}\n" for n in range(1, max(lines) + 1))
        (root / where).parent.mkdir(parents=True, exist_ok=True)
        (root / where).write_text(text, "utf-8")
        texts[where] = text
    return texts


def flagged(
    root: Path, sheets: dict[str, dict[int, str]]
) -> list[tuple[str, int, str]]:
    texts = plant(root, sheets)
    with mock.patch.object(rule, "ROOTS", rule.roots(root)):
        return [
            (where, line, message)
            for where, text in texts.items()
            for line, message in rule.check(Path(where), ast.parse(""), text)
        ]


@pytest.mark.parametrize("pr", OCCURRENCES)
def test_it_flags_each_occurrence(pr: str, tmp_path: Path) -> None:
    said = rule.MESSAGE.format
    wanted = [(w, n, said(":root", "--brushed", first)) for w, n, first in WANTED[pr]]
    assert flagged(tmp_path, OCCURRENCES[pr]) == wanted


def test_the_same_block_in_the_same_at_rules_is_flagged_in_any_spacing(
    tmp_path: Path,
) -> None:
    message = (
        "@media (width < 600px) { #deck .bar sets gap again with the value line 2"
        " already sets. Keep one."
    )
    assert flagged(tmp_path, FORMS) == [(DECK, 3, message)]


def test_a_rule_per_engine_and_a_font_face_pass(tmp_path: Path) -> None:
    assert flagged(tmp_path, TODAY) == []


def test_the_message_names_the_first_other_sheet_read_in_utf_8(tmp_path: Path) -> None:
    said = rule.MESSAGE.format
    wanted = [
        (where, 1, said(":root", "--dot", f"{FIRST[where]}:1")) for where in ORDER
    ]
    assert flagged(tmp_path, ORDER) == wanted


def test_the_roots_are_read_once_from_the_sheets_of_the_repo() -> None:
    assert {blocks for _, (blocks, *_) in rule.ROOTS} == {rule.ROOT_BLOCK}
