import ast
import re
from pathlib import Path

PYTEST_INI = (ROOT := Path(__file__).resolve().parents[2]) / "pytest.ini"
FOLDERS = ("src", "installer", "tools")
TESTS = re.findall("python_files = (.+)", PYTEST_INI.read_text("utf-8"))[0].split()
SCRIPT_CALL = re.compile(r"(\w+)\.(\w+)\(|(\w+) import (\w+)")
CALLER_NAME = re.compile(r"\b[A-Za-z_]\w*\b(?!\()")
WHO = ("no call passes", "only the tests pass")
SAY = "{} {} of {} anything but {}. Drop the parameter."
Use = tuple[str | None, Path, ast.Call | None]


def index() -> dict[str, list[Use]]:
    calls: dict[str, list[Use]] = {"main": [(None, ROOT, None)]}
    for path in (p for f in FOLDERS for p in (ROOT / f).rglob("*.p[sy]*")):
        source, where = path.read_text("utf-8", "ignore"), path.relative_to(ROOT)
        for a, b, c, d in SCRIPT_CALL.findall(source) if path.suffix == ".ps1" else []:
            calls.setdefault(b + d, []).append((a + c, where, None))
        nodes = list(ast.walk(ast.parse(source if path.suffix == ".py" else "")))
        mods = {a.asname or a.name: a.name for a in nodes if isinstance(a, ast.alias)}
        heads = {id(n.func): n for n in nodes if isinstance(n, ast.Call)}
        held = {n.value for n in nodes if isinstance(n, ast.Attribute | ast.Subscript)}
        uses = [n for n in nodes if type(getattr(n, "ctx", 0)) is ast.Load]
        for n in (n for n in uses if n not in held):
            *rest, name = ast.unparse(n).rsplit(".", 1)
            stem = mods.get(rest[0]) if rest else None if name in mods else where.stem
            calls.setdefault(name, []).append((stem, where, heads.get(id(n))))
    return calls


CALLS = index()


def values(where: Path, fn: ast.FunctionDef, param: str, default: ast.expr):
    names = [p.arg for p in fn.args.posonlyargs + fn.args.args if p.arg != "self"]
    shown, sets = ast.unparse(default), {b: set[str | None]() for b in (False, True)}
    calls = [c for c in CALLS.get(fn.name, []) if c[0] in (None, where.stem)]
    for _, caller, call in calls:
        passed = dict(zip(names, call.args, strict=False)) if call else {None: default}
        passed |= {k.arg: k.value for k in call.keywords} if call else {}
        reads = CALLER_NAME.search(text := ast.unparse(passed.get(param, default)))
        text = None if None in passed or (reads and text != shown) else text
        sets[any(map(caller.match, TESTS)) > any(map(where.match, TESTS))].add(text)
    return sets[False] or {shown}, bool(sets[True] - {shown})


def check(path: Path, tree: ast.Module, _source: str) -> list[tuple[int, str]]:
    classes = [c for c in ast.walk(tree) if isinstance(c, ast.ClassDef) and c.bases]
    skip, hits = {id(f) for c in classes for f in c.body}, list[tuple[int, str]]()
    for fn in (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)):
        a, pos, stub = fn.args, fn.args.posonlyargs + fn.args.args, path.match("*.pyi")
        defaults = [None] * (len(pos) - len(a.defaults)) + a.defaults + a.kw_defaults
        params = zip(pos + a.kwonlyargs, defaults, strict=True)
        for p, d in () if stub or id(fn) in skip or fn.name[:2] == "__" else params:
            found, tests = values(path, fn, p.arg, d or ast.Name(""))
            if len(found) == 1 and found.isdisjoint({None, ""}) and (tests or d):
                hits.append((p.lineno, SAY.format(WHO[tests], p.arg, fn.name, *found)))
    return hits
