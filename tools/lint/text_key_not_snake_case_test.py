import ast
from pathlib import Path

import pytest
import text_key_not_snake_case as rule
from run_test import read

OCCURRENCES = {
    "#782": ("ui/src/pieces/shutdown/texts.toml", 25, "shutdown.offText"),
    "#788": ("ui/src/pieces/welcome/texts.toml", 45, "devices.discordHint"),
    "#792": ("ui/src/pieces/search/texts.toml", 5, "search.promptShort"),
}
NEIGHBOURS = """\
["search.prompt"]
["offline.off_text"]
["devices.same_mic"]
"""


def flagged(path: str, source: str) -> list[int]:
    found = rule.check(Path(path), ast.parse(""), source)
    return [line for line, _ in found]


@pytest.mark.parametrize("pr", OCCURRENCES)
def test_it_flags_each_occurrence(pr: str) -> None:
    path, line, key = OCCURRENCES[pr]
    assert flagged(path, "\n" * (line - 1) + f'["{key}"]\n') == [line]


def test_snake_case_neighbours_pass() -> None:
    assert flagged("ui/src/pieces/offline/texts.toml", NEIGHBOURS) == []


def test_it_reads_each_texts_toml_of_src_and_no_other_toml(tmp_path: Path) -> None:
    wanted = sorted(["ui/src/texts.toml", *(path for path, *_ in OCCURRENCES.values())])
    planted = (*wanted, "ui/src/pieces/search/tokens.toml", "ui/texts.toml")
    assert read(rule.FILES, tmp_path, planted) == wanted
