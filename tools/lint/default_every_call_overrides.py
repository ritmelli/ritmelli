import ast
import re
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path

PYTEST_INI = (ROOT := Path(__file__).parents[2]) / "pytest.ini"
FOLDERS = ("src", "installer", "tools")
TESTS = re.findall("python_files = (.+)", PYTEST_INI.read_bytes().decode())[0].split()
SAY = "every call outside the tests gives {} of {}. Drop its default, and fix any test."


def uses(nodes: list[ast.AST], stem: str) -> Iterator[tuple[str, ast.Call | None]]:
    bound = dict[str, str]()
    for n in [n for n in nodes if isinstance(n, ast.Import | ast.ImportFrom)]:
        base = f"{n.module}." if isinstance(n, ast.ImportFrom) else ""
        bound |= {a.asname or a.name: base + a.name for a in n.names}
        yield from ((base + a.name, None) for a in n.names if a.asname == a.name)
    heads = {n.func: n for n in nodes if isinstance(n, ast.Call)}
    for n in nodes:
        if isinstance(n, ast.Name):
            yield bound.get(n.id, f"{stem}.{n.id}"), heads.get(n)
        elif isinstance(n, ast.Attribute):
            yield f".{n.attr}", heads.get(n)
            yield f"{bound.get(ast.unparse(n.value))}.{n.attr}", heads.get(n)


def index(root: Path) -> Iterator[tuple[Path, int, str]]:
    calls = defaultdict[str, list[ast.Call | None]](list)
    defs = defaultdict[str, list[tuple[Path, int, ast.arguments, bool]]](list)
    scripts = [p.read_bytes() for f in FOLDERS for p in (root / f).rglob("*.ps1")]
    for used in re.findall(r"\w+(?:\.| import )\w+", b"\n".join(scripts).decode()):
        calls[used.replace(" import ", ".")].append(None)
    for path in [p for f in FOLDERS for p in (root / f).rglob("*.py")]:
        tree = ast.parse("" if any(map(path.match, TESTS)) else path.read_text("utf-8"))
        nodes = list(ast.walk(tree))
        for name, call in uses(nodes, path.stem):
            calls[".".join(name.split(".")[-2:])].append(call)
        bases = {f: c.bases for c in nodes if type(c) is ast.ClassDef for f in c.body}
        for n in nodes:
            if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef):
                name = f"{'' if n in bases else path.stem}.{n.name}"
                defs[name].append((path, n.lineno, n.args, bool(bases.get(n))))
    for name, [(path, line, a, based), *others] in defs.items():
        pos = [p.arg for p in a.posonlyargs + a.args if p.arg not in ("self", "cls")]
        left = pos[len(pos) - len(a.defaults) :]
        left += [p.arg for i, p in enumerate(a.kwonlyargs) if a.kw_defaults[i]]
        for call in calls[name]:
            args, words = (call.args, call.keywords) if call else ((), ())
            star = [*map(type, args), ast.Starred].index(ast.Starred)
            left = [p for p in left if p in pos[:star] or p in [k.arg for k in words]]
        for p in left if calls[name] and not (based or others) else []:
            yield path.relative_to(root), line, SAY.format(p, name.split(".")[1])


FOUND = [*index(ROOT)]


def check(path: Path, _tree: ast.Module, _source: str) -> list[tuple[int, str]]:
    return [(line, said) for where, line, said in FOUND if where == path]
