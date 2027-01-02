"""A text of installed.py or legacy/folder.py written in quotes in another file. If one
side changes and the other does not, the new line stops finding what v0.7.0 left on the
PC. A test keeps the v0.7.0 value on its own, and a feature may not import either file,
so both are left out. One word counts in app.py and machine/, or as a path piece."""

import ast
import re
from pathlib import Path

PYTEST_INI = (ROOT := Path(__file__).resolve().parents[2]) / "pytest.ini"
TESTS = re.findall("python_files = (.+)", PYTEST_INI.read_text("utf-8"))[0].split()
SOURCES = ("src/ritmelli/machine/installed.py", "src/ritmelli/storage/legacy/folder.py")
LEFT_OUT = (SOURCES[0], "src/ritmelli/features/")
ONE_WORD = re.compile(r"[A-Za-z]+")
WHERE_A_WORD_COUNTS = ("src/ritmelli/app.py", "src/ritmelli/machine")


def text(node: ast.expr | None, known: dict[str, str | None]) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.FormattedValue) and isinstance(node.value, ast.Name):
        return known.get(node.value.id)
    if isinstance(node, ast.JoinedStr):
        parts = [t for part in node.values if (t := text(part, known)) is not None]
        return "".join(parts) if len(parts) == len(node.values) else None
    return None


def names(source: str) -> dict[str, list[str]]:
    known: dict[str, str | None] = {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign | ast.AnnAssign):
            target = node.target if isinstance(node, ast.AnnAssign) else node.targets[0]
            name, value = ast.unparse(target), node.value
            items = value.elts if isinstance(value, ast.Tuple) else [value]
            for i, each in enumerate(items):
                known[name if each is value else f"{name}[{i}]"] = text(each, known)
    return {t: [n for n, v in known.items() if v == t] for t in {*known.values()} if t}


NAMES = {
    t: f"the text of {' or '.join(n)} in {each[4:-3].replace('/', '.')}. Use the name."
    for each in SOURCES
    for t, n in names((ROOT / each).read_text("utf-8")).items()
}


def check(path: Path, tree: ast.Module, _source: str) -> list[tuple[int, str]]:
    if path.as_posix().startswith(LEFT_OUT) or any(map(path.match, TESTS)):
        return []
    words = any(path.is_relative_to(used) for used in WHERE_A_WORD_COUNTS)
    found: list[tuple[int, str | None]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(t := node.value, str):
            found += [(node.lineno, t)] if words or not ONE_WORD.fullmatch(t) else []
            found += [(node.lineno, t.split("/")[0])] if "/" in t else []
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            found.append((node.right.lineno, text(node.right, {})))
    return [(at, NAMES[t]) for at, t in dict.fromkeys(found) if t in NAMES]
