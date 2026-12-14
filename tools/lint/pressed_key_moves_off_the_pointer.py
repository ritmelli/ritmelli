import ast
import re
from pathlib import Path

FILES = "ui/src/**/*.css"
COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
RULE = re.compile(r"([^}]*)\{([^{]*?)\}")
SELECTOR = re.compile(r"(?:[^,(]|\([^)]*\))+")
PRESSED = re.compile(
    r"(\S*?)(?::is\(:active, \.down\)|:active|\.down)(?::not\([^)]*\))*"
    r"(::before|::after)?\s*$"
)
MOVE = re.compile(r"(?:transform|translate|scale):(?!\s*none)")
LAYER = re.compile(r"(?:inset|top|transform):")
MESSAGE = (
    "a pressed key moves its box: a release on its edge lands off it. Give the"
    " pressed key an empty ::before or ::after that keeps its press area."
)


def keys(prelude: str) -> list[tuple[str, str | None]]:
    found = [PRESSED.search(selector) for selector in SELECTOR.findall(prelude)]
    return [(key[1], key[2]) for key in found if key]


def check(_path: Path, _tree: ast.Module, source: str) -> list[tuple[int, str]]:
    source = COMMENT.sub(lambda comment: "\n" * comment[0].count("\n"), source)
    rules = [(rule.start(2), rule[2], keys(rule[1])) for rule in RULE.finditer(source)]
    held = {
        key
        for _, body, pressed in rules
        for key, layer in pressed
        if layer and LAYER.search(body)
    }
    found: list[tuple[int, str]] = []
    for start, body, pressed in rules:
        move = MOVE.search(body)
        if move and any(key not in held for key, _ in pressed):
            line = source.count("\n", 0, start + move.start()) + 1
            found.append((line, MESSAGE))
    return found
