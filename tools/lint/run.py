"""Check our lint rules, then run each one on the .py, .pyi and .spec files of src/,
installer/, tools/ and typings/.

A rule is tools/lint/<name>.py with check(path, tree, source) -> [(line, message)].
The path is relative to the repository root; the tree is the ast of the source.
A rule that sets FILES, a glob from the root, runs on those files instead, with an
empty tree.
The rules share the one tree of each text, also from ast.parse: never change a tree.
No rule gets a file under tools/lint/ruff/, the cases ruff_cases_test.py
runs ruff on."""

import ast
import gc
import re
import runpy
import sys
from collections.abc import Callable, Generator, Iterator
from contextlib import contextmanager
from functools import cache
from pathlib import Path
from typing import Any

PYTEST_INI = (ROOT := Path(__file__).resolve().parents[2]) / "pytest.ini"
FOLDERS = ("src", "installer", "tools", "typings")
SOURCES = (".py", ".pyi", ".spec")
MODULES = {"ast", "re", "tokenize", "pathlib", "dataclasses", "typing", "collections"}
MAX_LINES = 60
TESTS = re.findall("python_files = (.+)", PYTEST_INI.read_text("utf-8"))[0].split()

Check = Callable[[Path, ast.Module, str], list[tuple[int, str]]]
Checks = dict[str, tuple[Check, set[Path]]]


@contextmanager
def shared_trees() -> Generator[None]:
    parse, walk, unparse = ast.parse, ast.walk, ast.unparse
    trees: dict[Any, ast.Module] = {}

    def parsed(
        source: Any, filename: Any = "<unknown>", *args: Any, **kwargs: Any
    ) -> Any:
        if args or kwargs:
            return parse(source, filename, *args, **kwargs)
        if source not in trees:
            trees[source] = parse(source, filename)
        return trees[source]

    @cache
    def nodes(tree: ast.Module) -> list[ast.AST]:
        return list(walk(tree))

    def walked(node: ast.AST) -> Iterator[ast.AST]:
        return iter(nodes(node)) if isinstance(node, ast.Module) else walk(node)

    ast.parse, ast.walk, ast.unparse = parsed, walked, cache(unparse)
    gc.disable()
    try:
        yield
    finally:
        ast.parse, ast.walk, ast.unparse = parse, walk, unparse
        gc.enable()


def rules(lint: Path) -> list[Path]:
    paths = sorted(lint.glob("*.py"))
    return [p for p in paths if p.name != "run.py" and not any(map(p.match, TESTS))]


def imported(tree: ast.Module) -> list[str]:
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names.append("." * node.level + (node.module or ""))
    return names


def refusals(rule: Path) -> list[str]:
    where, test = f"tools/lint/{rule.name}", rule.with_name(f"{rule.stem}_test.py")
    found: list[str] = []
    if not test.exists():
        found.append(f"{where}: no tools/lint/{test.name}. Test it on its occurrences.")
    elif len(set(re.findall(r"#(\d+)", test.read_text(encoding="utf-8")))) < 2:
        found.append(
            f"tools/lint/{test.name}: cites fewer than two PRs. Cite each as #<n>."
        )
    source = rule.read_text(encoding="utf-8")
    if (lines := len(source.splitlines())) > MAX_LINES:
        found.append(f"{where}: {lines} lines, over {MAX_LINES}.")
    for name in imported(ast.parse(source)):
        if name.split(".")[0] not in MODULES:
            allowed = ", ".join(sorted(MODULES))
            found.append(f"{where}: imports {name}. A rule imports only {allowed}.")
    return found


def hits(root: Path, checks: Checks) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {name: [] for name in checks}
    for path in sorted({p for _, given in checks.values() for p in given}):
        where = path.relative_to(root)
        source = path.read_text(encoding="utf-8")
        python = path.suffix in SOURCES
        tree = ast.parse(source if python else "", filename=str(where))
        for name, (check, given) in checks.items():
            if path in given:
                for line, message in check(where, tree, source):
                    found[name].append(f"{where.as_posix()}:{line}: {name}: {message}")
    return found


@shared_trees()
def main(root: Path) -> int:
    lint = root / "tools" / "lint"
    found = [line for rule in rules(lint) for line in refusals(rule)]
    if not found:
        python = [
            p for f in FOLDERS for p in (root / f).rglob("*") if p.suffix in SOURCES
        ]
        checks: Checks = {}
        for rule in rules(lint):
            loaded = runpy.run_path(str(rule))
            paths = root.glob(loaded["FILES"]) if "FILES" in loaded else python
            given = {p for p in paths if not p.is_relative_to(lint / "ruff")}
            checks[rule.stem.replace("_", "-")] = loaded["check"], given
        found = [line for lines in hits(root, checks).values() for line in lines]
    for line in found:
        print(line)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(ROOT))
