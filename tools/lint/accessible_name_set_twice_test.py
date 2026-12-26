import ast
from pathlib import Path

import accessible_name_set_twice as rule
import pytest
from run_test import read

CASES = {
    "#796": (
        "ui/src/pieces/bar/piece.js",
        {
            62: '  mute.title = t("bar.mute");',
            63: '  mute.setAttribute("aria-label", mute.title);',
        },
        [63],
    ),
    "#1417": (
        "ui/src/pieces/search/piece.js",
        {
            238: '  clear.title = t("search.clear");',
            239: '  clear.setAttribute("aria-label", t("search.clear"));',
        },
        [239],
    ),
    "#1453": (
        "ui/src/pieces/queue/case.js",
        {
            37: '    lid.title = t(on ? "queue.close_list" : "queue.open_list");',
            38: '    lid.setAttribute("aria-label", lid.title);',
            52: '  clear.title = t("queue.clear");',
            53: '  clear.setAttribute("aria-label", clear.title);',
        },
        [38, 53],
    ),
    "#1499": (
        "ui/src/pieces/shelf/piece.js",
        {
            88: '<button type="button" class="arrow prev" aria-label="${t("shelf.prev")}" title="${t("shelf.prev")}">${ARROW_LEFT}</button>',
            89: '<button type="button" class="arrow next" aria-label="${t("shelf.next")}" title="${t("shelf.next")}">${ARROW_RIGHT}</button>',
        },
        [88, 89],
    ),
}
NEIGHBOURS = """\
  mute.setAttribute("aria-label", t("bar.mute"));
    mute.title = voice?.muted ? t("bar.muted_tap") : "";
  close.title = tools.t("stage.close");
  stage.setAttribute("aria-label", tools.t("stage.close"));
<button type="button" class="play" aria-label="${t("deck.play")}" title="${t("deck.pause")}"></button>
"""
OTHER_FORMS = """\
<button title="${t("stage.close")}" type="button"
  aria-label="${t("stage.close")}" class="close">${DOWN}</button>
  open.ariaLabel = t("devices.button");
  open.title = t("devices.button");
"""
SCRIPTS = ("ui/src/layouts/phone.js", "ui/src/main.js")


def flagged(path: str, source: str) -> list[int]:
    return [line for line, _ in rule.check(Path(path), ast.parse(""), source)]


@pytest.mark.parametrize("pr", CASES)
def test_it_flags_each_occurrence(pr: str) -> None:
    path, lines, expected = CASES[pr]
    source = "\n".join(lines.get(n, "") for n in range(1, max(lines) + 1))
    assert flagged(path, source) == expected


def test_another_text_another_element_or_another_key_passes(tmp_path: Path) -> None:
    assert flagged("ui/src/layouts/phone.js", NEIGHBOURS) == []
    wanted = sorted([*SCRIPTS, *(path for path, *_ in CASES.values())])
    assert read(rule.FILES, tmp_path, (*wanted, "ui/eslint.config.js")) == wanted


def test_a_tag_on_two_lines_the_property_and_a_title_after_are_flagged() -> None:
    assert flagged("ui/src/layouts/phone.js", OTHER_FORMS) == [1, 3]
