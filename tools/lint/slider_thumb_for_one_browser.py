import ast
import re
from pathlib import Path

FILES = "ui/src/**/*.css"
COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
PRELUDE = re.compile(r"(?<![^{};])[^{};]++(?=\{)")
SELECTOR = re.compile(r"(?:[^,(]|\([^)]*\))+")
CHROME = "::-webkit-slider-thumb"
FIREFOX = "::-moz-range-thumb"
MESSAGE = (
    "Firefox does not read this name, so its thumb keeps another size. Write {} in"
    " this sheet too."
)


def check(_path: Path, _tree: ast.Module, source: str) -> list[tuple[int, str]]:
    source = COMMENT.sub(lambda comment: "\n" * comment[0].count("\n"), source)
    found = [
        (rule.start() + each.end(), " ".join(each[0].split()))
        for rule in PRELUDE.finditer(source)
        for each in SELECTOR.finditer(rule[0].rstrip())
    ]
    written = {selector for _, selector in found}
    return [
        (source[:end].count("\n") + 1, MESSAGE.format(twin))
        for end, selector in found
        if selector.endswith(CHROME)
        and (twin := selector.replace(CHROME, FIREFOX)) not in written
    ]
