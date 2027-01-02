import ast
import re
from collections.abc import Iterator
from pathlib import Path

PYTEST_INI = Path(__file__).parents[2] / "pytest.ini"
TESTS = re.findall("python_files = (.+)", PYTEST_INI.read_bytes().decode())[0].split()
LATE = re.compile(r"\bDEFAULT\b.*(Error|Exception)\b")
MESSAGE = (
    "this fake refuses a call by its position, so one more call before it breaks the"
    " test with the code right. Refuse by the path or by what the call takes."
)


def names(items: list[ast.expr]) -> Iterator[str]:
    """What each item is called, also the ones inside *[mock.DEFAULT] * 2."""
    for item in items:
        match item.func if isinstance(item, ast.Call) else item:
            case ast.Starred(ast.BinOp(ast.List(inner))):
                yield from names(inner)
            case ast.Attribute(_, name) | ast.Name(name):
                yield name
            case _:
                pass


def check(path: Path, tree: ast.Module, _source: str) -> list[tuple[int, str]]:
    if not any(map(path.match, TESTS)):
        return []
    lists = [n for n in ast.walk(tree) if isinstance(n, ast.List | ast.Tuple)]
    return [(n.lineno, MESSAGE) for n in lists if LATE.search(" ".join(names(n.elts)))]
