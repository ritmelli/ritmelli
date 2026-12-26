import ast
from pathlib import Path

import dialog_with_no_accessible_name as rule
import pytest
from run_test import read

QUEUE = """\
const SKELETON = `<header><h2></h2><button type="button" class="clear"></button></header><ol></ol>
<p class="empty"></p><button type="button" class="autoplay" role="switch"></button>
<dialog><form method="dialog"><p></p><button value="no"></button><button value="yes"></button></form></dialog>`;
"""
SHELF = """\
<dialog><form method="dialog"><h2>${t("shelf.rename_title")}</h2>
<label>${t("shelf.rename_label")} <input></label>
<p><button type="button">${t("shelf.cancel")}</button> <button value="save">${t("shelf.save_name")}</button></p>
</form></dialog>
<dialog><form method="dialog"><h2></h2><p>${t("shelf.delete_text")}</p>
<p><button>${t("shelf.cancel")}</button> <button class="delete" value="delete">${t("shelf.delete")}</button></p>
</form></dialog>`;
"""
CASES = {
    "#786": ("ui/src/pieces/queue/piece.js", 17, QUEUE, [19]),
    "#783": ("ui/src/pieces/shelf/piece.js", 49, SHELF, [49, 53]),
}
NAMED = """\
<!-- each role="dialog" below is named -->
<dialog aria-labelledby="queue-clear-asked"><form method="dialog"><p id="queue-clear-asked"></p>
<dialog aria-labelledby="shelf-rename-title"><form method="dialog"><h2 id="shelf-rename-title">${t("shelf.rename_title")}</h2>
<dialog aria-labelledby="shelf-delete-title"><form method="dialog"><h2 id="shelf-delete-title"></h2><p>${t("shelf.delete_text")}</p>
  root.innerHTML = `<div class="card" role="alertdialog" aria-modal="true" aria-labelledby="offline-title"
    aria-describedby="offline-text"><h2 id="offline-title"></h2><p id="offline-text"></p><p class="retrying"></p></div>`;
  const dialog = Object.assign(document.createElement("dialog"), { id: "confirm" });
  dialog.setAttribute("aria-labelledby", title.id);
  const dialog = Object.assign(document.createElement("dialog"), { id: root.id, ariaLabel: t("usage.title") });
"""
UNNAMED = """\
const CARD = `<div class="card" role="dialog" aria-modal="true"><h2></h2></div>`;
const ALERT = `<div class="card" role="alertdialog" aria-modal="true"><h2></h2></div>`;
const BOX = `<dialog class="box"><form method="dialog"></form></dialog>`;
  stage.setAttribute("role", "dialog");
  const a = Object.assign(document.createElement("dialog"), { id: "a" });
  a.append(form);
  a.setAttribute("aria-label", t("a.title"));
  b.setAttribute("aria-label", t("b.title"));
  const b = document.createElement("dialog");
"""
SCRIPTS = ("ui/src/layouts/phone.js", "ui/src/main.js")


def flagged(path: str, first: int, source: str) -> list[int]:
    found = rule.check(Path(path), ast.parse(""), "\n" * (first - 1) + source)
    return [line for line, _ in found]


@pytest.mark.parametrize("pr", CASES)
def test_it_flags_each_occurrence(pr: str) -> None:
    path, first, source, lines = CASES[pr]
    assert flagged(path, first, source) == lines


def test_the_dialogs_named_in_their_tag_or_on_the_next_line_pass() -> None:
    assert flagged("ui/src/pieces/shutdown/piece.js", 1, NAMED) == []


def test_a_role_dialog_and_a_name_past_the_next_line_are_flagged() -> None:
    assert flagged("ui/src/layouts/phone.js", 1, UNNAMED) == [1, 2, 3, 4, 5, 9]


def test_it_reads_each_script_of_src_and_none_outside(tmp_path: Path) -> None:
    wanted = sorted([*SCRIPTS, *(path for path, *_ in CASES.values())])
    assert read(rule.FILES, tmp_path, (*wanted, "ui/eslint.config.js")) == wanted
