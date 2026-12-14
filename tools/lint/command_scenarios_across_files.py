import ast
import re
from pathlib import Path

PYTEST_INI = (ROOT := Path(__file__).parents[2]) / "pytest.ini"
TESTS = re.findall("python_files = (.+)", PYTEST_INI.read_bytes().decode())[0].split()
HELD = {
    "src/ritmelli/features/devices/choose_devices.py": 9,
    "src/ritmelli/features/library/delete.py": 17,
    "src/ritmelli/features/playback/play.py": 6,
    "src/ritmelli/features/queue/enqueue.py": 8,
    "src/ritmelli/features/queue/move.py": 5,
    "src/ritmelli/features/queue/remove.py": 6,
    "src/ritmelli/features/queue/shuffle.py": 6,
}
MESSAGE = "{} scenarios of {} across {} test files, over 3. Cut a repeated one."


def bound(nodes: list[ast.stmt]) -> dict[str, ast.expr]:
    found = [n for node in nodes for n in ast.walk(node) if isinstance(n, ast.Assign)]
    return {t.id: n.value for n in found for t in n.targets if isinstance(t, ast.Name)}


def cases(test: ast.FunctionDef) -> int:
    count = 1
    for mark in test.decorator_list:
        match mark:
            case ast.Call(args=[_, ast.List() | ast.Tuple() as given]):
                count *= len(given.elts)
            case _:
                pass
    return count


def sent(test: ast.FunctionDef, names: dict[str, ast.expr]) -> set[str]:
    calls = [n for n in ast.walk(test) if isinstance(n, ast.Call)]
    runs = [call.args[-1] for call in calls if getattr(call.func, "id", "") == "run"]
    last = max(runs, key=lambda each: each.lineno, default=ast.Constant(None))
    last = (names | bound(test.body)).get(ast.unparse(last), last)
    whole = test if isinstance(last, ast.Name) else last
    return {n.id for n in ast.walk(whole) if isinstance(n, ast.Name)}


def scenarios(tree: ast.Module, commands: set[str]) -> int:
    names = bound([n for n in tree.body if isinstance(n, ast.Assign)])
    tests = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
    named = [n for n in tests if n.name.startswith("test")]
    return sum(cases(n) for n in named if commands & sent(n, names))


def check(path: Path, tree: ast.Module, _source: str) -> list[tuple[int, str]]:
    classes = [n for n in tree.body if isinstance(n, ast.ClassDef)]
    mine = {n.name for n in classes if "Command" in map(ast.unparse, n.bases)}
    inside = mine and path.parent.parent.as_posix() == "src/ritmelli/features"
    tests = [f for t in TESTS for f in (ROOT / path.parent).glob(t)] if inside else []
    counts = [n for f in tests if (n := scenarios(ast.parse(f.read_bytes()), mine))]
    shown = MESSAGE.format(sum(counts), " or ".join(mine), len(counts))
    return [] if sum(counts) <= HELD.get(path.as_posix(), 3) else [(1, shown)]
