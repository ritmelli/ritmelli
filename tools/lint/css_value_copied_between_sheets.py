import ast
import re
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).parents[2]
FILES = "ui/src/**/*.css"
SHORTEST_COPY = 60
COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
VALUE = re.compile(r""":((?:"[^"]*"|'[^']*'|[^;{}])++)(?=[;}])""")
MESSAGE = (
    "this value is also in {}. Write it once, as a token on :root of"
    " ui/src/pieces/glass.css, and its var() in each sheet."
)


def long_values(source: str) -> list[tuple[int, str]]:
    source = COMMENT.sub(lambda comment: "\n" * comment[0].count("\n"), source)
    found = [(v.start(), " ".join(v[1].split())) for v in VALUE.finditer(source)]
    return [
        (source.count("\n", 0, start) + 1, value)
        for start, value in found
        if len(value) >= SHORTEST_COPY
    ]


def sheets(root: Path) -> dict[str, set[str]]:
    found: dict[str, set[str]] = defaultdict(set)
    for path in root.glob(FILES):
        for _, value in long_values(path.read_bytes().decode()):
            found[value].add(path.relative_to(root).as_posix())
    return found


SHEETS = sheets(REPO)


def check(path: Path, _tree: ast.Module, source: str) -> list[tuple[int, str]]:
    return [
        (line, MESSAGE.format(", ".join(others)))
        for line, value in long_values(source)
        if (others := sorted(SHEETS[value] - {path.as_posix()}))
    ]
