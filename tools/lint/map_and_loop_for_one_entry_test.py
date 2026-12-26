import ast
from pathlib import Path

import map_and_loop_for_one_entry as rule
import pytest
from run_test import SCRIPTS, read

CASES = {
    "#1961": (
        "ui/src/pieces/deck/transport.js",
        "turned",
        {
            29: '  const turned = [repeat && turnKey(repeat, "repeat", { send, mirror }, told)];',
            54: "    for (const paint of turned) paint?.();",
        },
    ),
    "#1962": (
        "ui/src/layouts/desk.js",
        "held",
        {
            292: "  const held = [places.hero];",
            302: "    const seen = scrolled ? (shelfShows ? tabs : (held.find((place) => from(place) >= 0) ?? tabs)) : undefined;",
            310: "    depths = new Map([tabs, ...held].map((place) => [place, below(place, column) + column.scrollTop]));",
        },
    ),
}
WALKED = """\
  const watched = [
    column,
  ];
  watched.forEach((each) => resized.observe(each));
const marks = ["(,"];
const drawn = marks.map(icon);
const quotes = ['",'];
const kinds = quotes.flatMap(cut);
const names = [`${t("shelf.one")}, `];
if (names.some(long)) wrap();
const steps = [(each) => { press(each); lift(each); }];
const ready = steps.every(Boolean) && steps.filter(seen);
const row = [cells[0]];
for (const each of row) arrow.append(each, rows);
"""
KEPT = """\
const faders = [volume];
faders.push(monitor);
for (const each of faders) draw(each);
mirror.subscribe(() => turn(draws.findIndex(due)));
const draws = [paint];
for (const each of draws) each();
const waiting = [img];
pictures.set(id, waiting);
for (const each of waiting) shown(each, found);
const panes = [
  ...TABS,
];
panes.map(mount);
const parts = [t("queue.bpm", { bpm }), length];
for (const each of parts) line.append(each);
const brackets = ["(", ")"];
brackets.map(icon);
const icons = ["", "bell"];
icons.map(part);
const stack = [root];
while (stack.length) stack.push(...stack.pop().children);
const sounds = [first];
for (const each of sounds.slice(1)) row.append(each);
seed.rows = [row];
seed.rows.map(draw);
const near = [onward].filter(seen);
for (const each of near) each.focus();
const sequence = [];
for (const each of sequence) play(each);
export const SIDE = [".deck"];
row.append(...SIDES, BROADSIDE.map(part));
"""


def flagged(source: str) -> list[tuple[int, str]]:
    return rule.check(Path(), ast.parse(""), source)


@pytest.mark.parametrize("pr", CASES)
def test_it_flags_each_occurrence_at_its_path(pr: str, tmp_path: Path) -> None:
    path, name, lines = CASES[pr]
    source = "\n".join(lines.get(n, "") for n in range(1, max(lines) + 1))
    assert flagged(source) == [(min(lines), rule.MESSAGE.format(name))]
    wanted = sorted([*SCRIPTS, path])
    assert read(rule.FILES, tmp_path, (*wanted, "ui/eslint.config.js")) == wanted


def test_one_entry_is_flagged_with_any_walk_and_whatever_the_entry_holds() -> None:
    assert [(line, said.split()[0]) for line, said in flagged(WALKED)] == [
        (1, "watched"),
        (5, "marks"),
        (7, "quotes"),
        (9, "names"),
        (11, "steps"),
        (13, "row"),
    ]


def test_a_list_that_grows_holds_more_or_is_wanted_as_a_list_passes() -> None:
    assert flagged(KEPT) == []
