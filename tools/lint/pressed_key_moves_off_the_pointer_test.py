import ast
from pathlib import Path

import pressed_key_moves_off_the_pointer as rule
import pytest

TOP = """\
#app :is(#pairing-open, #devices > button, #shutdown > button):active {
  transform: translateY(3px);
}
"""
TOP_LAYER = """\
#app :is(#mute > button, #pairing-open, #devices > button, #shutdown > button):is(:active, .down),
#app #search .to-shelf:is(:active, .down) {
  transform: translateY(3px); border-image: var(--mold-object-pressed);
}
/* A pressed key sinks, under a finger from the touch, by the class that pieces/press.js puts, since a phone gives
   :active late. A layer keeps its old top under the pointer, so a press on its top edge still clicks it. */
#app :is(#mute > button, #pairing-open, #devices > button, #shutdown > button):is(:active, .down)::after,
#app #search .to-shelf:is(:active, .down)::after {
  content: ""; position: absolute; inset: -3px 0 0;
}
"""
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
    "#1337": (23, TOP, [24], TOP_LAYER),
    "#1336": (111, DECK, [112], DECK + DECK_LAYER),
    "#1354": (67, STAGE, [67], STAGE + STAGE_LAYER),
    "#1358": (
        36,
        MUTE + "\n" * 41 + PLAY + "\n" * 4 + EFFECT,
        [36, 78, 86],
        MUTE + PLAY + EFFECT + BAR_LAYERS,
    ),
    "#1657": (18, BUTTONS, [18], BUTTONS + BUTTONS_LAYER),
}
FORMS = """\
/* A key sinks while :active,
   or .down under a finger */ #search .to-shelf.down { transform: translateY(3px); }
#stage > header .mute:active { transform: scale(.9); }
#app #mute > button.down { translate: 0 3px; }
#buttons button:is(:active, .down) { scale: .94; }
#pairing-open:active, #search .to-shelf:is(:active, .down) { transform: translateY(3px); }
#search .to-shelf:is(:active, .down)::after { content: ""; position: absolute; inset: -3px 0 0; }
#buttons button:is(:active, .down) { transform: none !important; }
#shelf :is(.play, .card):is(:active, .down) .cover { filter: none; transform: scale(.98); }
"""
READ = ("ui/src/layouts/phone.css", "ui/src/pieces/queue/case.css")


def flagged(first: int, css: str) -> list[int]:
    found = rule.check(Path(), ast.parse(""), "\n" * (first - 1) + css)
    return [line for line, _ in found]


@pytest.mark.parametrize("pr", CASES)
def test_it_flags_each_occurrence_and_not_the_key_with_its_layer(pr: str) -> None:
    first, css, lines, layered = CASES[pr]
    assert (flagged(first, css), flagged(1, layered)) == (lines, [])


def test_each_press_and_move_is_flagged_but_none_a_descendant_or_a_comment(
    tmp_path: Path,
) -> None:
    for path in (*READ, "ui/shots/x.css"):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).touch()
    read = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.glob(rule.FILES))
    assert read == list(READ)
    assert flagged(1, FORMS) == [3, 4, 5, 6]
