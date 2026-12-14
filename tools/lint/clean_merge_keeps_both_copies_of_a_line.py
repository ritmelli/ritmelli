import ast
import re
from pathlib import Path

FILES = "ui/src/**/*.css"
COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
MARK = re.compile(r"[{};]")
ROOT_BLOCK = (":root",)
MESSAGE = "{} sets {} again with the value {} already sets. Keep one."
Declaration = tuple[tuple[str, ...], str, str, int]


def declarations(source: str) -> list[Declaration]:
    text = COMMENT.sub(lambda m: re.sub(r"[^\n]", " ", m[0]), source)
    blocks: list[str] = []
    found: list[Declaration] = []
    start = 0
    for mark in MARK.finditer(text):
        piece = text[start : mark.start()]
        if mark[0] == "{":
            blocks.append(" ".join(piece.split()))
        elif ":" in piece and "@font-face" not in blocks:
            name, _, value = piece.partition(":")
            line = text.count("\n", 0, start + len(piece) - len(piece.lstrip())) + 1
            found.append((tuple(blocks), name.strip(), " ".join(value.split()), line))
        if mark[0] == "}":
            del blocks[-1:]
        start = mark.end()
    return found


def roots(root: Path) -> list[tuple[str, Declaration]]:
    sheets = sorted(root.glob(FILES))
    texts = {p.relative_to(root).as_posix(): p.read_text("utf-8") for p in sheets}
    return [
        (sheet, each)
        for sheet, text in texts.items()
        for each in declarations(text)
        if each[0] == ROOT_BLOCK
    ]


ROOTS = roots(Path(__file__).parents[2])


def check(path: Path, _tree: ast.Module, source: str) -> list[tuple[int, str]]:
    held: dict[tuple[tuple[str, ...], str, str], str] = {}
    for sheet, (blocks, name, value, line) in ROOTS:
        if sheet != path.as_posix():
            held.setdefault((blocks, name, value), f"{sheet}:{line}")
    found: list[tuple[int, str]] = []
    for blocks, name, value, line in declarations(source):
        if (key := (blocks, name, value)) in held:
            found.append((line, MESSAGE.format(" { ".join(blocks), name, held[key])))
        held.setdefault(key, f"line {line}")
    return found
