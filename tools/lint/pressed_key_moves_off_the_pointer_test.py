import ast
from pathlib import Path

import pressed_key_moves_off_the_pointer as rule
import pytest

ROOT = Path(__file__).resolve().parents[2]
DECK = """\
#deck:not(.desk *) .buttons button:not(.toggle):is(:active, .down):not(:disabled) {
  transform: translateY(3px); box-shadow: inset 0 2px 0 rgba(0, 0, 0, .3); border-image: var(--mold-object-pressed);
}
"""
DECK_LAYER = """\
#deck:not(.desk *) .buttons button:not(.toggle):is(:active, .down):not(:disabled)::before {
  content: ""; position: absolute; inset: -3px 0 0;
}
"""
STAGE = "#stage > header .mute:is(:active, .down) { transform: scale(.9); }\n"
STAGE_LAYER = """\
#stage > header .mute:is(:active, .down)::before { content: ""; position: absolute; inset: -3px; }
"""
MUTE = "#bar .mute:is(:active, .down) { transform: scale(.9); }\n"
PLAY = """\
#bar .play:is(:active, .down):not(:disabled) { transform: translateY(2px); }
#bar .play:is(:active, .down):not(:disabled)::before { background-position: 0 0, 0 0; }
"""
EFFECT = """\
#bar .effect::after { inset: -5px -12px -21px; }
#bar .effect svg { width: 8px; height: 8px; }
#bar .effect:is(:active, .down) { transform: translateY(1px); }
"""
BAR_LAYERS = """\
#bar .mute:is(:active, .down)::after { content: ""; position: absolute; inset: calc(50% - 50% / .9); border-radius: 50%; }
#bar .play:is(:active, .down):not(:disabled)::after { transform: translateY(-2px); background-position: 50% calc(50% + 2px); }
#bar .effect:is(:active, .down)::after { top: -6px; }
"""
BUTTONS = "#buttons button:is(:active, .down) { transform: scale(.94); }\n"
BUTTONS_LAYER = """\
#buttons button:is(:active, .down)::before { content: ""; position: absolute; inset: -3px; }
"""
CASES = {
    "#1336": ("ui/src/pieces/deck/piece.css", 111, DECK, [112], DECK + DECK_LAYER),
    "#1354": ("ui/src/layouts/phone.css", 67, STAGE, [67], STAGE + STAGE_LAYER),
    "#1358": (
        "ui/src/pieces/bar/piece.css",
        36,
        MUTE + "\n" * 41 + PLAY + "\n" * 4 + EFFECT,
        [36, 78, 86],
        MUTE + PLAY + EFFECT + BAR_LAYERS,
    ),
    "#1657": ("ui/src/layouts/phone.css", 18, BUTTONS, [18], BUTTONS + BUTTONS_LAYER),
}
FORMS = """\
#stage > header .mute:active { transform: scale(.9); }
#app #mute > button.down { translate: 0 3px; }
#buttons button:is(:active, .down) { scale: .94; }
#pairing-open:active, #search .to-shelf:is(:active, .down) { transform: translateY(3px); }
#search .to-shelf:is(:active, .down)::after { content: ""; position: absolute; inset: -3px 0 0; }
#buttons button:is(:active, .down) { transform: none !important; }
"""


def flagged(path: str, first: int, css: str) -> list[int]:
    assert ROOT / path in ROOT.glob(rule.FILES)
    found = rule.check(Path(path), ast.parse(""), "\n" * (first - 1) + css)
    return [line for line, _ in found]


@pytest.mark.parametrize("pr", CASES)
def test_it_flags_each_occurrence_and_not_the_key_with_its_layer(pr: str) -> None:
    path, first, css, lines, layered = CASES[pr]
    assert (flagged(path, first, css), flagged(path, 1, layered)) == (lines, [])


def test_each_form_of_a_press_and_of_a_move_is_flagged_but_none() -> None:
    assert flagged("ui/src/base.css", 1, FORMS) == [1, 2, 3, 4]
