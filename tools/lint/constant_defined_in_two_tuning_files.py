"""A name of a Constant that two tuning.py files of src/ define. Two copies of one tuned
number drift apart when only one changes; two numbers under one name read as one."""

import ast
from pathlib import Path

ROOT = Path(__file__).parents[2]
TUNING = "tuning.py"
MESSAGE = (
    "{} is also a Constant of {}. One tuned number: keep it in one tuning file both"
    " read; two numbers: give each its own name."
)


def constants(tree: ast.Module) -> dict[str, int]:
    found: dict[str, int] = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign | ast.AnnAssign):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        call = node.value
        if isinstance(call, ast.Call) and ast.unparse(call.func) == "Constant":
            for target in targets:
                found[ast.unparse(target)] = target.lineno
    return found


def defined(root: Path) -> dict[str, list[str]]:
    where: dict[str, list[str]] = {}
    for path in root.glob(f"src/**/{TUNING}"):
        for name in constants(ast.parse(path.read_bytes())):
            where.setdefault(name, []).append(path.relative_to(root).as_posix())
    return where


DEFINED = defined(ROOT)


def check(path: Path, tree: ast.Module, _source: str) -> list[tuple[int, str]]:
    if path.name != TUNING:
        return []
    return [
        (line, MESSAGE.format(name, " and ".join(others)))
        for name, line in constants(tree).items()
        if (others := [p for p in DEFINED.get(name, []) if p != path.as_posix()])
    ]
