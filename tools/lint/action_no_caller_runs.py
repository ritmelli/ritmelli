import ast
import re
from pathlib import Path

PYTEST_INI = (ROOT := Path(__file__).parents[2]) / "pytest.ini"
FOLDERS = ("src", "installer", "tools")
REACH = ("src", "installer")
TESTS = re.findall("python_files = (.+)", PYTEST_INI.read_text("utf-8"))[0].split()
TEST_SIDE = (*TESTS, "conftest.py", "src/ritmelli/testing.py")
DEFS = ast.FunctionDef | ast.AsyncFunctionDef
MESSAGE = "only tests read {}. Delete it, or add the code that calls it."
Reads = set[tuple[str, str]]


def reads(path: Path) -> Reads:
    source = path.read_text("utf-8")
    nodes, bound = list(ast.walk(ast.parse(source))), dict[str, str]()
    for node in [n for n in nodes if isinstance(n, ast.Import | ast.ImportFrom)]:
        base = f"{node.module}." if isinstance(node, ast.ImportFrom) else ""
        bound |= {a.asname or a.name: base + a.name for a in node.names}
    values = {n: ast.unparse(n.value) for n in nodes if isinstance(n, ast.Attribute)}
    found = {(bound.get(v, v).split(".")[-1], n.attr) for n, v in values.items()}
    passed = [ast.unparse(a) for n in nodes if isinstance(n, ast.Call) for a in n.args]
    found |= {(bound[v], "*") for v in passed if v in bound}
    tails = [m.split(".")[-2:] for m in bound.values() if "." in m]
    return found | {(module, name) for module, name in tails}


def index(root: Path) -> tuple[Reads, Reads]:
    paths = list(root.glob("*.py"))
    paths += (p for f in FOLDERS for p in (root / f).rglob("*.py"))
    by_tests, by_code, cases = Reads(), Reads(), root / "tools/lint/ruff"
    for path in paths:
        if not path.is_relative_to(cases):
            test = any(map(path.match, TEST_SIDE))
            (by_tests if test else by_code).update(reads(path))
    return by_tests, by_code


READ = index(ROOT)


def loaded(tree: ast.Module, skipped: ast.stmt) -> set[str]:
    nodes = [n for s in tree.body if s is not skipped for n in ast.walk(s)]
    return {n.id for n in nodes if isinstance(n, ast.Name) and type(n.ctx) is ast.Load}


def check(path: Path, tree: ast.Module, _source: str) -> list[tuple[int, str]]:
    stem = path.parent.name if path.stem == "__init__" else path.stem
    module = ".".join(path.with_suffix("").parts[1:]).removesuffix(".__init__")
    skip = any(map(path.match, TEST_SIDE)) or (module, "*") in READ[1]
    if path.parts[0] not in REACH or skip:
        return []
    only_tests = {n for m, n in READ[0] - READ[1] if m == stem}
    defs = [n for n in tree.body if isinstance(n, DEFS)]
    plain = [n for n in defs if ast.Call not in map(type, n.decorator_list)]
    unread = [n for n in plain if n.name in only_tests - loaded(tree, n)]
    return [(n.lineno, MESSAGE.format(n.name)) for n in unread]
