import ast
import re
from collections import defaultdict
from pathlib import Path

FILES = "ui/src/**/*.css"
SHEETS = ("ui/src/base.css", "ui/src/pieces/glass.css")
REPO = Path(__file__).parents[2]
TOKENS_BLOCK = re.compile(r":root\s*\{[^}]*\}")
TOKEN = re.compile(r"(--[\w-]+):\s*([^;]+)")
LITERAL = re.compile(
    r"rgba?\((\d+)[\s,]+(\d+)[\s,]+(\d+)([^)]*)\)|#([\dA-F]{6})", re.IGNORECASE
)
LONGER_THAN_A_COLOR = 25
MESSAGE = "{} repeats {}. Write the var(){}."
ALPHA = ", and for an alpha of N%, color-mix(in srgb, var(--name) N%, transparent)"


def color(literal: re.Match[str]) -> int:
    rgb = literal[5] or "".join(f"{int(n):02X}" for n in literal.group(1, 2, 3))
    return int(rgb, 16)


def key(value: str) -> int | str | None:
    if (lone := LITERAL.fullmatch(value)) and not lone[4]:
        return color(lone)
    return value if len(value) >= LONGER_THAN_A_COLOR else None


def declared(path: str, source: str) -> list[tuple[re.Match[str], int | str]]:
    roots = TOKENS_BLOCK.finditer(source if path in SHEETS else "")
    found = [t for root in roots for t in TOKEN.finditer(source, *root.span())]
    return [(t, value) for t in found if (value := key(t[2])) is not None]


def tokens(sheets: dict[str, str]) -> dict[int | str, str]:
    found: dict[int | str, list[str]] = defaultdict(list)
    for sheet, source in sheets.items():
        for token, value in declared(sheet, source):
            found[value].append(f"var({token[1]}) of {sheet}")
    return {value: " or ".join(names) for value, names in found.items()}


TOKENS = tokens({sheet: (REPO / sheet).read_text("utf-8") for sheet in SHEETS})


def check(path: Path, _tree: ast.Module, source: str) -> list[tuple[int, str]]:
    own = {token.span(2) for token, _ in declared(path.as_posix(), source)}
    copies = [value for value in TOKENS if isinstance(value, str)]
    marks = [(m, color(m), m[0], ALPHA) for m in LITERAL.finditer(source)] + [
        (m, value, "the whole value", "")
        for value in copies
        for m in re.finditer(re.escape(value), source)
    ]
    return sorted(
        (source.count("\n", 0, m.start()) + 1, MESSAGE.format(text, TOKENS[k], hint))
        for m, k, text, hint in marks
        if k in TOKENS and m.span() not in own
    )
