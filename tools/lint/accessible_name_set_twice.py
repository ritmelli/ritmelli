import ast
import re
from pathlib import Path

FILES = "ui/src/**/*.js"
LABEL = re.compile(r'(\w+)\.(?:setAttribute\("aria-label", (.+)\)|ariaLabel = (.+));')
TITLE = re.compile(r"(\w+)\.title = (.+);")
TAG = re.compile(r'(?:aria-label|title)="(.+)"[^>]*(?:aria-label|title)="\1"(?=[\s>])')
MESSAGE = (
    "the same text as aria-label and as title: a screen reader says it twice. Keep one."
)


def twice(line: str, beside: list[str]) -> bool:
    if not (label := LABEL.search(line)):
        return False
    name, text = label[1], label[2] or label[3]
    titles = [TITLE.search(each) for each in beside]
    return text == f"{name}.title" or any(
        title and title[1] == name and title[2] == text for title in titles
    )


def check(_path: Path, _tree: ast.Module, source: str) -> list[tuple[int, str]]:
    lines = ["", *source.splitlines(), ""]
    made = [
        n
        for n, line in enumerate(lines[1:-1], 1)
        if twice(line, [lines[n - 1], lines[n + 1]])
    ]
    tags = [source[: tag.start()].count("\n") + 1 for tag in TAG.finditer(source)]
    return [(n, MESSAGE) for n in sorted(made + tags)]
