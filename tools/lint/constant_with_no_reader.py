import ast
import re
from pathlib import Path

PYTEST_INI = (ROOT := Path(__file__).resolve().parents[2]) / "pytest.ini"
FOLDERS = ("src", "installer", "tools")
TESTS = re.findall("python_files = (.+)", PYTEST_INI.read_text("utf-8"))[0].split()
MESSAGE = "no code in the repo reads {}. Delete it, or add it with its reader."


def read_elsewhere(root: Path) -> set[tuple[str, str]]:
    paths = list(root.glob("*.py"))
    paths += (p for f in FOLDERS for p in (root / f).rglob("*.py"))
    read: set[tuple[str, str]] = set()
    for path in [p for p in paths if not p.is_relative_to(root / "tools/lint/ruff")]:
        nodes = list(ast.walk(ast.parse(path.read_text("utf-8"))))
        bound = {a.asname or a.name: a.name for a in nodes if isinstance(a, ast.alias)}
        pairs = [(n.value, n.attr) for n in nodes if isinstance(n, ast.Attribute)]
        read |= {(bound.get(v.id, ""), a) for v, a in pairs if isinstance(v, ast.Name)}
        for node in [n for n in nodes if isinstance(n, ast.ImportFrom)]:
            read |= {((node.module or "").split(".")[-1], a.name) for a in node.names}
    return read


READ = read_elsewhere(ROOT)


def defined(node: ast.stmt, path: Path) -> list[tuple[int, str]]:
    if isinstance(node, ast.FunctionDef):
        test = node.name.startswith("test") and any(map(path.match, TESTS))
        registered = {ast.unparse(d) for d in node.decorator_list} - {"pytest.fixture"}
        return [] if test or registered else [(node.lineno, node.name)]
    single = [node.target] if isinstance(node, ast.AnnAssign) else []
    targets = node.targets if isinstance(node, ast.Assign) else single
    return [(t.lineno, t.id) for t in targets if type(t) is ast.Name and t.id.isupper()]


def check(path: Path, tree: ast.Module, _source: str) -> list[tuple[int, str]]:
    stem = path.parent.name if path.stem == "__init__" else path.stem
    names = [n for n in ast.walk(tree) if isinstance(n, ast.Name)]
    known = {name for module, name in READ if module == stem}
    known |= {n.id for n in names if isinstance(n.ctx, ast.Load)}
    known |= {n.arg for n in ast.walk(tree) if isinstance(n, ast.arg)}
    body = [] if path.suffix == ".pyi" else tree.body
    found = [pair for node in body for pair in defined(node, path)]
    return [(line, MESSAGE.format(name)) for line, name in found if name not in known]
