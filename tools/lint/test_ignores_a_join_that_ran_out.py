import ast
import re
from collections.abc import Iterator
from pathlib import Path

PYTEST_INI = Path(__file__).resolve().parents[2] / "pytest.ini"
TESTS = re.findall("python_files = (.+)", PYTEST_INI.read_text("utf-8"))[0].split()
A_SECOND_OR_MORE = re.compile(r".+\.join\((timeout=)?[1-9][\d.]*\)")
MESSAGE = (
    "this join gives up at its limit and nobody asks is_alive(), so the test goes on"
    " with the thread still running. Write join(), which the time limit of the test"
    " ends, or assert that the thread ended."
)


def functions(node: ast.AST) -> Iterator[ast.AST]:
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef):
            yield child
        else:
            yield from functions(child)


def check(path: Path, tree: ast.Module, _source: str) -> list[tuple[int, str]]:
    if not any(map(path.match, TESTS)):
        return []
    return [
        (node.lineno, MESSAGE)
        for function in functions(tree)
        if ".is_alive" not in ast.unparse(function)
        for node in ast.walk(function)
        if isinstance(node, ast.Expr)
        and A_SECOND_OR_MORE.fullmatch(ast.unparse(node.value))
    ]
