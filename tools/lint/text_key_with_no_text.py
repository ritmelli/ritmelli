import ast
import re
from pathlib import Path

FILES = "ui/src/**/*.js"
TEXTS = ("ui/src/**/texts.toml", "src/**/messages.toml")
TABLE = re.compile(r'(?m)^\["([^"]+)')
WRITTEN = re.compile(r'"((\w+)(?:\.[\w-]+)+)"')
MESSAGE = (
    "no texts.toml and no messages.toml has the key {}. Write one that exists, or"
    " add its text."
)


def keys(root: Path) -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for path in [path for each in TEXTS for path in root.glob(each)]:
        for key in TABLE.findall(path.read_text("utf-8")):
            found.setdefault(key.split(".")[0], set()).add(key)
    return found


KEYS = keys(Path(__file__).parents[2])


def check(_path: Path, _tree: ast.Module, source: str) -> list[tuple[int, str]]:
    return [
        (source.count("\n", 0, text.start()) + 1, MESSAGE.format(text[1]))
        for text in WRITTEN.finditer(source)
        if text[2] in KEYS
        and text[1] not in KEYS[text[2]]
        and not text[1].endswith(".css")
    ]
