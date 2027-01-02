import ast
import re
from collections import abc, defaultdict
from pathlib import Path

PYTEST_INI = (ROOT := Path(__file__).resolve().parents[2]) / "pytest.ini"
TESTS = re.findall("python_files = (.+)", PYTEST_INI.read_text("utf-8"))[0].split()
FOLDERS = (".github", "filter", "installer", "src", "tools")
SUFFIXES = (".ps1", ".yml", ".sh", ".bat", ".iss")
TRIVIAL = r".{0,25}$|#Requires |\$\w+Preference = "
SKIPPED = {".py": r"|import |from \S+ import |@", ".yml": r"|(- )?[\w-]+:( |$)"}
SMALLEST_COPY = 80
MESSAGE = "{} repeats {}. Keep one copy, in a place both files use."
Signature = type("Signature", (str,), {})


def script(path: Path) -> list[str]:
    lines = list(map(str.strip, (source := path.read_text("utf-8-sig")).splitlines()))
    kept = [app := not any(map(path.match, TESTS))] * len(lines)
    for node in ast.walk(ast.parse(source if path.suffix == ".py" else "")):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            for n in range(node.lineno - 1, node.end_lineno or 0):
                kept[n] = app or not node.name.startswith("test")
                lines[n] = (str, Signature)[n + 1 < node.body[0].lineno](lines[n])
    trivial = re.compile(TRIVIAL + SKIPPED.get(path.suffix, ""))
    return [t if kept[n] and not trivial.match(t) else "" for n, t in enumerate(lines)]


def scripts(root: Path) -> dict[str, list[str]]:
    paths = [p for f in FOLDERS for p in (root / f).rglob("*") if p.suffix in SUFFIXES]
    paths += (root / "src").rglob("*.py")
    return {p.relative_to(root).as_posix(): script(p) for p in sorted(paths)}


def run(one: list[str], two: list[str], i: int, j: int) -> range:
    back = [*map(str.__eq__, one[:i][::-1], two[:j][::-1]), False].index(False)
    return range(i - back, i + [*map(str.__eq__, one[i:], two[j:]), False].index(False))


def span(path: str, at: list[int], by: int) -> str:
    return f"{path}:{at[0] + by + 1}" + (f"-{at[-1] + by + 1}" if len(at) > 1 else "")


def copies(texts: dict[str, list[str]]) -> abc.Iterator[str]:
    places: dict[str, list[tuple[str, int]]] = defaultdict(list)
    for path, n in [(p, n) for p in texts for n, t in enumerate(texts[p]) if t]:
        places[texts[path][n]].append((path, n))
    pairs = [(x, y) for s in places.values() for x in s for y in s if x[0] < y[0]]
    for (a, i), (b, j) in pairs:
        counted = [n for n in run(texts[a], texts[b], i, j) if texts[a][n]]
        copied = [texts[a][n] for n in counted if i == counted[0]]
        if str in map(type, copied) and sum(map(len, copied)) >= SMALLEST_COPY:
            yield MESSAGE.format(span(a, counted, 0), span(b, counted, j - i))


FOUND = [*copies(scripts(ROOT))]


def check(path: Path, _tree: ast.Module, _source: str) -> list[tuple[int, str]]:
    return [(1, m) for m in FOUND] if path.name == Path(__file__).name else []
