import ast
import re
from pathlib import Path

FILES = "ui/src/**/*.js"
LIST = re.compile(r"const (\w+) = (?=\[)")
TOKEN = re.compile(r"([\"'`]).*?\1|.")
DEPTH = {**dict.fromkeys("([{", 1), **dict.fromkeys(")]}", -1)}
ONE_ENTRY = re.compile(r"\[(?!\s*\.\.\.)[^,;]+,?\s*\];")
METHODS = "map|flatMap|forEach|find|filter|some|every"
MESSAGE = "{} is a list of one entry that the code walks. Name the entry and use it."


def top_level(source: str) -> str:
    depth, kept = 0, ""
    for token in TOKEN.finditer(source):
        depth += DEPTH.get(token[0], 0)
        if depth < 2:
            kept += "_" if token[1] else token[0]
    return kept


def only_walked(name: str, source: str) -> bool:
    rest, walks = re.subn(
        rf"of {name}\)|\.\.\.{name}\b(?![.\[])|\b{name}\.(?:{METHODS})\(", "", source
    )
    return walks > 0 and len(re.findall(rf"\b{name}\b", rest)) == 1


def check(_path: Path, _tree: ast.Module, source: str) -> list[tuple[int, str]]:
    return [
        (source.count("\n", 0, made.start()) + 1, MESSAGE.format(made[1]))
        for made in LIST.finditer(source)
        if ONE_ENTRY.match(top_level(source[made.end() :]))
        and only_walked(made[1], source)
    ]
