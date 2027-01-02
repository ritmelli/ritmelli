import ast
import re
from collections.abc import Iterator
from pathlib import Path

PYTEST_INI = (ROOT := Path(__file__).parents[2]) / "pytest.ini"
TESTS = re.findall("python_files = (.+)", PYTEST_INI.read_bytes().decode())[0].split()
FEATURES = "src/ritmelli/features"
MESSAGE = "{0}.state goes on without {0}.events, and {1} can give some. Merge them too."


def used_whole(node: ast.AST) -> set[ast.AST]:
    nodes = set(ast.walk(node))
    parts = {n.value for n in nodes if isinstance(n, ast.Attribute)}
    return nodes - parts - {n.left for n in nodes if isinstance(n, ast.Compare)}


def called(node: ast.AST) -> set[str]:
    calls = [n.func for n in used_whole(node) if isinstance(n, ast.Call)]
    return {func.id for func in calls if isinstance(func, ast.Name)}


def reached(name: str, path: Path) -> Iterator[ast.FunctionDef]:
    places = [(name, path)]
    for step, where in places:
        for node in ast.parse(where.read_bytes()).body if where.is_file() else ():
            found: list[tuple[str, Path]] = []
            if isinstance(node, ast.ImportFrom):
                module = ROOT.joinpath("src", *f"{node.module}".split("."))
                names = [a.name for a in node.names if step == (a.asname or a.name)]
                found = [(each, module.with_suffix(".py")) for each in names]
            elif isinstance(node, ast.FunctionDef) and node.name == step:
                yield node
                found = [(each, where) for each in called(node)]
            places += [each for each in found if each not in places]


def writes_events(function: ast.FunctionDef) -> bool:
    calls = [n for n in ast.walk(function) if isinstance(n, ast.Call)]
    third = [ast.unparse(n.func) for n in calls if n.args[2:]]
    return "Outcome" in third or "events" in {k.arg for n in calls for k in n.keywords}


def check(path: Path, tree: ast.Module, _source: str) -> list[tuple[int, str]]:
    hits: set[tuple[int, str]] = set()
    inside = path.is_relative_to(FEATURES) and not any(map(path.match, TESTS))
    for fn in [n for n in ast.walk(tree) if inside and isinstance(n, ast.FunctionDef)]:
        nodes = list(ast.walk(fn))
        names = [n for n in used_whole(fn) if isinstance(n, ast.Name)]
        used = {n.id for n in names if isinstance(n.ctx, ast.Load)}
        used |= {ast.unparse(n) for n in nodes if isinstance(n, ast.Attribute)}
        for node in nodes:
            if isinstance(node, ast.Assign | ast.AnnAssign | ast.NamedExpr):
                name = ast.unparse(next(ast.iter_child_nodes(node)))
                taken = used & {name, f"{name}.state", f"{name}.events"}
                for each in called(node) if taken == {f"{name}.state"} else ():
                    if any(map(writes_events, reached(each, ROOT / path))):
                        hits.add((node.lineno, MESSAGE.format(name, each)))
    return sorted(hits)
