import ast
from pathlib import Path

import slider_thumb_for_one_browser as rule
from run_test import read

MIX = """\
#mix input::-moz-range-thumb { width: 16px; height: 26px; border-radius: 4px; background: var(--aluminium-light); }
#mix:has(> canvas) input::-webkit-slider-thumb { width: 24px; height: 40px; margin-top: -16px; }
"""
DECK = """\
#deck:has(> canvas[data-drawn]) .bar::-webkit-slider-thumb { appearance: none; width: 16px; height: 26px; }
"""
CASES = {
    "#882": (MIX, 2, "#mix:has(> canvas) input::-moz-range-thumb"),
    "#889": (DECK, 1, "#deck:has(> canvas[data-drawn]) .bar::-moz-range-thumb"),
}
LISTS = """\
/* Firefox reads
   #hero .bar::-moz-range-thumb { width: 1px; } */
#hero .bar::-webkit-slider-thumb, #dock .bar::-webkit-slider-thumb,
:is(#mix, #player)
  input::-webkit-slider-thumb
{ width: 24px; }
#dock .bar::-moz-range-thumb, :is(#mix, #dock) input::-moz-range-thumb { width: 24px; }
"""
NESTED = """\
@media (pointer: coarse) { #hero .bar::-webkit-slider-thumb { width: 44px } #dock { color: red;
  .bar::-webkit-slider-thumb { width: 44px; } } }
"""
WITH_TWINS = """\
@supports selector(::-webkit-slider-thumb) { #mix input { appearance: none; } }
#mix input::-webkit-slider-thumb, :is(#hero, #player) .bar::-webkit-slider-thumb { width: 24px; }
:is(#hero, #player)
  .bar::-moz-range-thumb { width: 24px } #mix input::-moz-range-thumb{ width: 24px; }
"""


def flagged(css: str) -> list[tuple[int, str]]:
    return rule.check(Path(), ast.parse(""), css)


def said(*twins: tuple[int, str]) -> list[tuple[int, str]]:
    return [(line, rule.MESSAGE.format(twin)) for line, twin in twins]


def test_it_flags_each_occurrence_until_the_sheet_has_the_twin() -> None:
    for css, line, twin in CASES.values():
        assert flagged(css) == said((line, twin))
        assert flagged(f"{css}{twin} {{ width: 24px; }}\n") == []


def test_each_selector_of_a_list_needs_a_twin_with_the_same_start() -> None:
    hero, player = "#hero .bar", ":is(#mix, #player) input"
    lines = [(3, f"{hero}{rule.FIREFOX}"), (5, f"{player}{rule.FIREFOX}")]
    assert flagged(LISTS) == said(*lines)
    nested = [(1, f"{hero}{rule.FIREFOX}"), (2, f".bar{rule.FIREFOX}")]
    assert flagged(NESTED) == said(*nested)


def test_a_sheet_with_each_twin_passes_and_only_a_sheet_is_read(tmp_path: Path) -> None:
    assert flagged(WITH_TWINS) == []
    sheets = ["ui/src/base.css", "ui/src/pieces/mix/piece.css"]
    assert read(rule.FILES, tmp_path, (*sheets, "ui/shots/page.css")) == sheets
