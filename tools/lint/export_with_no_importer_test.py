import ast
from pathlib import Path
from unittest import mock

import export_with_no_importer as rule
import pytest

REPO = Path(__file__).parents[2]
SEARCH = "ui/src/pieces/search/piece.js"
AIR = "ui/src/pieces/deck/air.js"
BOARD = "ui/src/pixel/sheets/board.js"
ENGINE = "ui/src/pixel/engine.js"
LETTERS = "ui/src/pixel/letters.js"
BAR = "ui/src/pieces/bar/piece.js"
SAID = (
    "{} is exported and no other file of ui/src imports it. Drop the export, or"
    " delete it if nothing reads it."
)


def lines(at: dict[int, str]) -> str:
    return "".join(f"{at.get(n, '')}\n" for n in range(1, max(at) + 1))


def hits(where: str, at: dict[int, str]) -> list[str]:
    return [f"{where}:{line}: {SAID.format(name)}" for line, name in at.items()]


def importing(names: str, where: str, line: int = 1) -> str:
    return lines({line: f'import {{ {names} }} from "{where}";'})


OCCURRENCES = {
    "#1627": (
        {
            SEARCH: lines(
                {
                    30: 'export const NARROW = matchMedia("(max-width: 899.98px)");',
                    32: "export const TWO_DECK = matchMedia("
                    '"(min-width: 1400px) and (min-aspect-ratio: 20/19)");',
                    88: "export function mount(root, { send, mirror, t }) {",
                }
            ),
            "ui/src/layouts/desk.js": importing(
                "mount as search", "../pieces/search/piece.js", 12
            ),
        },
        hits(SEARCH, {30: "NARROW", 32: "TWO_DECK"}),
    ),
    "#1680": (
        {
            AIR: lines(
                {
                    28: "export function deckSecond(mirror) {",
                    41: "export function position(mirror) {",
                    50: "export function comingIn(mirror) {",
                    61: "export function paceOf(mirror) {",
                    68: "export function clock(seconds) {",
                    93: "export function since(plan, seconds) {",
                    109: "export function speedAt(plan, out) {",
                    120: "export function untilCross(plan) {",
                    130: "export function crossed(plan, out) {",
                }
            ),
            "ui/src/pieces/deck/piece.js": importing("clock, paceOf", "./air.js", 8),
            "ui/src/pieces/deck/seek.js": importing("clock, position", "./air.js", 2),
            "ui/src/pieces/mix/piece.js": importing(
                "clock, comingIn, crossed, position, since", "../deck/air.js", 4
            ),
            "ui/src/pieces/next_deck/piece.js": importing(
                "deckSecond, since, untilCross", "../deck/air.js", 3
            ),
        },
        hits(AIR, {109: "speedAt"}),
    ),
    "#1517": (
        {
            BOARD: lines(
                {
                    20: "export const DESK_HEIGHT = 1026;",
                    26: "export const EPS = 1e-3;",
                    59: "export const even = (v) => Math.round(v / CELL + EPS) * CELL;",
                    75: "export function bspline(points) {",
                    99: "export function cableGrid(W, H) {",
                    218: "export function mixerPlug(T, col, row, dir) {",
                    510: "export function paintedBox(element) {",
                    523: "export function rightJacks(M, P) {",
                    717: "export function board(desk, effects, mix, shelf) {",
                }
            ),
            "ui/src/layouts/desk-pixel.js": importing(
                "board", "../pixel/sheets/board.js", 3
            ),
        },
        hits(
            BOARD,
            {
                20: "DESK_HEIGHT",
                26: "EPS",
                59: "even",
                75: "bspline",
                99: "cableGrid",
                218: "mixerPlug",
                510: "paintedBox",
                523: "rightJacks",
            },
        ),
    ),
    "#774": (
        {
            ENGINE: lines({33: "export const dim = (color, k) =>"}),
            LETTERS: lines(
                {
                    1: "/**",
                    2: " * REGULAR writes the counts: digits 7 cells high, an x 5.",
                    3: " */",
                    43: "export const REGULAR = {",
                }
            ),
        },
        hits(ENGINE, {33: "dim"}) + hits(LETTERS, {43: "REGULAR"}),
    ),
}
EXPORTS = {
    ENGINE: lines(
        {
            27: "export const rgb = (r, g, b, a = 255) => "
            "((a << 24) | (b << 16) | (g << 8) | r) >>> 0;",
            29: "export const OUTLINE = rgb(26, 11, 4);",
            30: "export let scale = { factor: 1, left: 0, top: 0 };",
            31: "export class Sheet {",
            32: "export function* cells(sheet) {",
        }
    ),
    BAR: lines({49: "export function mount(root, { send, mirror, t }) {"}),
    "ui/src/send.js": lines({26: "export async function send(name, args) {"}),
    "ui/src/texts.js": lines({26: "export function t(key, params = {}) {"}),
}
IMPORTS = {
    "ui/src/pixel/sheets/deck.js": importing(
        "CELL, OUTLINE, dot, paint, rgb", "../engine.js"
    )
    + '  "Á": "A\\u0301",\n',
    "ui/src/layouts/phone.js": importing("mount as bar", "../pieces/bar/piece.js"),
    "ui/src/main.js": importing("send", "./send.js") + importing("t", "./texts.js"),
    "ui/src/layouts/desk-pixel.js": (
        'import {\n  cells, scale,\n} from "../pixel/engine.js";\n'
        '/** @import { Sheet } from "../pixel/engine.js" */\n'
    ),
}
EVERY_FORM = [
    *hits(ENGINE, {27: "rgb", 29: "OUTLINE", 30: "scale", 31: "Sheet", 32: "cells"}),
    *hits(BAR, {49: "mount"}),
    *hits("ui/src/send.js", {26: "send"}),
    *hits("ui/src/texts.js", {26: "t"}),
]
NAMED = set("CELL OUTLINE Sheet cells dot mount paint rgb scale send t".split())


def flagged(root: Path, files: dict[str, str]) -> list[str]:
    for where, text in files.items():
        (root / where).parent.mkdir(parents=True, exist_ok=True)
        (root / where).write_text(text, "utf-8")
    with mock.patch.object(rule, "IMPORTED", rule.imported(root)):
        return [
            f"{where}:{line}: {message}"
            for where, text in files.items()
            for line, message in rule.check(Path(where), ast.parse(""), text)
        ]


@pytest.mark.parametrize("pr", OCCURRENCES)
def test_it_flags_each_occurrence_on_its_line(pr: str, tmp_path: Path) -> None:
    files, found = OCCURRENCES[pr]
    assert flagged(tmp_path, files) == found


def test_each_form_of_export_and_of_import_is_read(tmp_path: Path) -> None:
    alone = flagged(tmp_path / "alone", EXPORTS)
    read = flagged(tmp_path / "read", EXPORTS | IMPORTS)
    named = rule.imported(tmp_path / "read")
    assert (alone, read, named) == (EVERY_FORM, [], NAMED)


def test_it_reads_the_imports_of_the_repo_it_sits_in() -> None:
    assert rule.IMPORTED == rule.imported(REPO) != set()
