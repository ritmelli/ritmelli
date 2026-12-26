import ast
from pathlib import Path

import css_value_copied_between_sheets as rule
import pytest

LIVE = rule.SHEETS
BASE = "ui/src/base.css"
PHONE = "ui/src/layouts/phone.css"
GLASS = "ui/src/pieces/glass.css"
DECK = "ui/src/pieces/deck/piece.css"
HERO = "ui/src/pieces/hero/piece.css"
PLAYER = "ui/src/pieces/player/piece.css"
REQUEST = "ui/src/pieces/request/piece.css"
SHELF = "ui/src/pieces/shelf/piece.css"
WELCOME = "ui/src/pieces/welcome/piece.css"
OUTSIDE = "ui/shots/page.css"
SAID = (
    "this value is also in {}. Write it once, as a token on :root of"
    " ui/src/pieces/glass.css, and its var() in each sheet."
)
NOTICE_LAMP = """\
#notice .lamp {
  flex: none; width: 10px; height: 10px; border-radius: 50%; box-shadow: 0 0 0 2px #1A0B04;
  background: radial-gradient(circle at 35% 35%, #FFD1C6, var(--signal) 55%, #9B2F20);
}
"""
WELCOME_LAMP = """\
#welcome .lamp.alert { background: radial-gradient(circle at 35% 35%, #FFD1C6, var(--signal) 55%, #9B2F20); }
"""
DECK_LAMP = """\
#deck:not(.desk *) > .error > .lamp {
  flex: none; width: 10px; height: 10px; margin-top: 5px; border-radius: 50%;
  background: radial-gradient(circle at 35% 35%, #FFD1C6, var(--signal) 55%, #9B2F20);
  box-shadow: 0 0 10px 2px color-mix(in srgb, var(--signal) 50%, transparent);
}
"""
SHELF_LAMP = """\
#shelf .download:has(.error) .sleeve::before {
  content: ""; position: absolute; left: 10px; top: 10px; width: 10px; height: 10px; border-radius: 50%;
  background: radial-gradient(circle at 35% 35%, #FFD1C6, var(--signal) 55%, #9B2F20); box-shadow: 0 0 10px 2px color-mix(in srgb, var(--signal) 50%, transparent);
}
"""
HERO_CONTINUE = """\
#hero .continue {
  border: 1px solid rgb(255 255 255 / 26%); border-top-color: rgb(255 255 255 / 38%); border-radius: 24px;
  background: linear-gradient(rgb(255 255 255 / 16%), rgb(255 255 255 / 6%));
}
"""
PLAYER_CONTINUE = """\
#player .continue {
  border-top-color: rgb(255 255 255 / 38%); border-radius: 999px;
  background: linear-gradient(rgb(255 255 255 / 16%), rgb(255 255 255 / 6%));
  box-shadow: inset 0 1px rgb(255 255 255 / 24%); font-size: 14px;
}
"""
DIALOG_KEY = """\
dialog.glass-floating button.glass-key, #shutdown .choices button, #pairing dialog button {
  border: 1px solid rgb(255 255 255 / 15%); line-height: normal;
  background: linear-gradient(165deg, rgb(255 255 255 / 16%), rgb(255 255 255 / 6%));
  box-shadow: inset 0 1px rgb(255 255 255 / 7%);
}
"""
REQUEST_KEY = """\
#request :is(input, button) {
  height: 44px; border: 1px solid rgb(255 255 255 / 15%); border-radius: 999px;
  background: linear-gradient(165deg, rgb(255 255 255 / 16%), rgb(255 255 255 / 6%));
  box-shadow: inset 0 1px rgb(255 255 255 / 7%);
}
"""


def said(line: int, others: str) -> tuple[int, str]:
    return line, SAID.format(others)


OCCURRENCES = {
    "#1342": {BASE: (61, NOTICE_LAMP), WELCOME: (20, WELCOME_LAMP)},
    "#1373": {BASE: (63, NOTICE_LAMP), DECK: (60, DECK_LAMP), SHELF: (80, SHELF_LAMP)},
    "#1805": {HERO: (97, HERO_CONTINUE), PLAYER: (41, PLAYER_CONTINUE)},
    "#2184": {GLASS: (95, DIALOG_KEY), REQUEST: (4, REQUEST_KEY)},
}
WANTED = {
    "#1342": {BASE: [said(63, WELCOME)], WELCOME: [said(20, BASE)]},
    "#1373": {
        BASE: [said(65, f"{DECK}, {SHELF}")],
        DECK: [said(62, f"{BASE}, {SHELF}"), said(63, SHELF)],
        SHELF: [said(82, f"{BASE}, {DECK}"), said(82, DECK)],
    },
    "#1805": {HERO: [said(99, PLAYER)], PLAYER: [said(43, HERO)]},
    "#2184": {GLASS: [said(97, REQUEST)], REQUEST: [said(6, GLASS)]},
}
SIXTY = "inset 0 1px rgb(255 255 255 / 7%), 0 2px 5px rgb(0 0 0 / 7%)"
FIFTY_NINE = "inset 0 1px rgb(255 255 255 / 7%), 0 2px 5px rgb(0 0 0 / 1)"
DOUBLE = "url(\"data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg'/>\")"
SINGLE = "url('data:image/svg+xml;utf8,<svg xmlns=\"http://www.w3.org/2000/svg\"/>')"
FORMS = f"""\
/* The shadow of a key,
   in two layers. */ .key {{ box-shadow: {SIXTY}; }}
:root {{ --key-shadow : {SIXTY} }}
.key:hover {{
  box-shadow: inset 0 1px rgb(255 255 255 / 7%),
    0 2px 5px rgb(0 0 0 / 7%);
}}
.key::before {{ content: {DOUBLE}; }}
.key::after {{ content: {SINGLE}; }}
"""
COPIES = f"a {{ box-shadow: {SIXTY}; mask: {DOUBLE}; cursor: {SINGLE}; }}\n"
SELECTOR = (
    "#deck:not(.desk *) .buttons button:not(.toggle):is(:active, .down):not(:disabled)"
)
TOKEN = f"""\
:root {{ --key-shadow: {SIXTY}; }}
.key {{ box-shadow: var(--key-shadow); }}
.field {{ box-shadow: {FIFTY_NINE}; }}
{SELECTOR} {{ color: white; }}
"""
READER = f"""\
/* The look of a key is
   box-shadow: {SIXTY}; */
#deck .key {{ box-shadow: var(--key-shadow); }}
#deck .field {{ box-shadow: {FIFTY_NINE}; }}
#deck .lamp {{ background: {DOUBLE}; }}
#deck .lamp.alert {{ background: {DOUBLE}; }}
{SELECTOR} {{ color: black; }}
"""
ALLOWED = {GLASS: (1, TOKEN), DECK: (1, READER)}


def flagged(
    root: Path, sheets: dict[str, tuple[int, str]], monkeypatch: pytest.MonkeyPatch
) -> dict[str, list[tuple[int, str]]]:
    sources = {f: "\n" * (first - 1) + css for f, (first, css) in sheets.items()}
    for where, css in sources.items():
        (root / where).parent.mkdir(parents=True, exist_ok=True)
        (root / where).write_text(css, "utf-8")
    monkeypatch.setattr(rule, "SHEETS", rule.sheets(root))
    return {f: rule.check(Path(f), ast.parse(""), css) for f, css in sources.items()}


def test_it_flags_each_occurrence_and_names_the_other_sheets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    prs = OCCURRENCES.items()
    found = {pr: flagged(tmp_path / pr, sheets, monkeypatch) for pr, sheets in prs}
    assert found == WANTED


def test_each_way_to_write_the_value_is_flagged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    found = flagged(tmp_path, {PHONE: (1, FORMS), BASE: (1, COPIES)}, monkeypatch)
    lines = [said(line, BASE) for line in (2, 3, 5, 8, 9)]
    assert found == {PHONE: lines, BASE: [said(1, PHONE)] * 3}


def test_a_value_of_one_sheet_a_shorter_one_and_a_long_selector_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    found = flagged(tmp_path, ALLOWED | {OUTSIDE: (1, COPIES)}, monkeypatch)
    assert (found[GLASS], found[DECK]) == ([], [])


def test_the_values_it_compares_come_from_the_sheets_of_this_repo() -> None:
    assert GLASS in {sheet for named in LIVE.values() for sheet in named}
