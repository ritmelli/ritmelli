import ast
import re
from pathlib import Path

PYTEST_INI = (ROOT := Path(__file__).resolve().parents[2]) / "pytest.ini"
FOLDERS = ("src", "installer", "tools")
TESTS = re.findall("python_files = (.+)", PYTEST_INI.read_text("utf-8"))[0].split()
SCRIPT_CALL = re.compile(r"(\w+)\.(\w+)\(|(\w+) import (\w+)")
CALLER_NAME = re.compile(r"\b[A-Za-z_]\w*\b(?!\()")
FIX = re.compile(r"(?<!\.)(?:None|True|False|[a-z\d_]+\.[A-Z\d_]+)\b(?![(.])")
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
        for n in {n for n in nodes if type(getattr(n, "ctx", None)) is ast.Load} - held:
            *rest, name = ast.unparse(n).rsplit(".", 1)
            if not rest or id(n) in heads or rest[0] in {*mods, "self", "cls"}:
                s = mods.get(rest[0]) if rest else None if name in mods else where.stem
                calls.setdefault(name, []).append((s, where, heads.get(id(n))))
    return calls


CALLS = index()


def values(where: Path, fn: ast.FunctionDef, p: str, default: ast.expr):
    names = [p.arg for p in fn.args.posonlyargs + fn.args.args if p.arg != "self"]
    shown, sets = ast.unparse(default), {b: set[str | None]() for b in (False, True)}
    for _, c, call in [u for u in CALLS.get(fn.name, ()) if u[0] in (None, where.stem)]:
        passed = dict(zip(names, call.args, strict=False)) if call else {None: default}
        passed |= {k.arg: k.value for k in call.keywords} if call else {}
        r = CALLER_NAME.search(FIX.sub("", text := ast.unparse(passed.get(p, default))))
        text = None if None in passed or (r and text != shown) else text
        sets[any(map(c.match, TESTS)) > any(map(where.match, TESTS))].add(text)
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
