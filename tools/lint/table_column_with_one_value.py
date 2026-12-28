import ast
import re
from collections.abc import Iterator
from pathlib import Path

PYTEST_INI = Path(__file__).parents[2] / "pytest.ini"
TESTS = re.findall("python_files = (.+)", PYTEST_INI.read_bytes().decode())[0].split()
MESSAGE = (
    "the column {} of this table is {} in every row. Take it out, and write the value"
    " in the body of the test."
)


def items(node: ast.expr) -> list[ast.expr]:
    return node.elts if isinstance(node, ast.Tuple | ast.List) else []


def names(head: ast.expr) -> list[str]:
    if isinstance(head, ast.Constant):
        return re.findall(r"\w+", str(head.value))
    return [ast.unparse(name).strip("'") for name in items(head)]


def tables(tree: ast.Module) -> Iterator[tuple[int, ast.expr, ast.expr]]:
    for node in ast.walk(tree):
        if isinstance(node, ast.For):
            yield node.lineno, node.target, node.iter
        elif isinstance(node, ast.Call):
            given = [*node.args, *[k.value for k in node.keywords]]
            if ast.unparse(node.func).endswith("parametrize"):
                yield node.lineno, given[0], given[1]


def fixed(head: ast.expr, body: ast.expr) -> Iterator[tuple[str, str]]:
    columns, rows = names(head), [items(row) for row in items(body)]
    if len(columns) > 1 and len(rows) > 1 and {*map(len, rows)} == {len(columns)}:
        for i, name in enumerate(columns):
            first, *others = {ast.unparse(row[i]) for row in rows}
            if not others:
                yield name, first.encode("ascii", "backslashreplace").decode()


def check(path: Path, tree: ast.Module, _source: str) -> list[tuple[int, str]]:
    if not any(map(path.match, TESTS)):
        return []
    return [
        (line, MESSAGE.format(name, value))
        for line, head, body in tables(tree)
        for name, value in fixed(head, body)
    ]
