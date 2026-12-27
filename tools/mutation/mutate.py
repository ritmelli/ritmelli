import ast
import configparser
import copy
import ctypes
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import tomllib
from collections.abc import Callable, Generator, Iterator
from contextlib import AbstractContextManager, contextmanager, nullcontext
from fnmatch import fnmatchcase
from itertools import pairwise
from pathlib import Path
from typing import cast

from ritmelli.ports.process.child import CREATE_SUSPENDED, terminate
from ritmelli.ports.process.windows_job import WindowsJob, let_run, windows_job

CASES = "tools/lint/ruff/*"
BUILT = ("filter/apo/saida/*.dll", "filter/bench/out/*.dll")
CONFORMANCE = "src/ritmelli/features"
PAIRS = (
    (ast.Lt, ast.LtE),
    (ast.Gt, ast.GtE),
    (ast.Eq, ast.NotEq),
    (ast.In, ast.NotIn),
    (ast.Is, ast.IsNot),
)
Comparison = type[ast.cmpop]
SWAP: dict[Comparison, Comparison] = {**dict(PAIRS), **{b: a for a, b in PAIRS}}
NO_CONTEXT = ast.parse("__import__('contextlib').nullcontext()", mode="eval").body
NO_ARGUMENTS = cast(ast.Call, ast.parse("f(*(), **{})", mode="eval").body)
LIST = ast.parse("list", mode="eval").body
SYMBOL = re.compile(r"\\(?:u....|.)|\(\?:|\[\^?|.")
ATOM = re.compile(r"[$^]|\\[bBdDsSwW]")
QUANTIFIER = re.compile(r"(?:[*+?]|\{\d*,?\d*\})\??")
Node = ast.stmt | ast.expr | ast.keyword | ast.pattern
Site = tuple[str, ast.AST, str, Node]
GIT_TIMEOUT = 60.0
TESTS_TIMEOUT = 120.0
JOB_ACCOUNTING = 1
ACTIVE_PROCESSES = 10
SET_CHILD_SUBREAPER = 36
GET_CHILD_SUBREAPER = 37
WNOHANG = 1
TEST_FAILED = 255


def collected(root: Path) -> list[str]:
    pytest_ini = configparser.ConfigParser()
    pytest_ini.read(root / "pytest.ini", encoding="utf-8")
    return pytest_ini["pytest"]["python_files"].split()


def changed(root: Path, base: str) -> dict[str, set[int]]:
    git = ["git", "diff", "-U0", "--no-prefix", "--diff-filter=d", base, "--", "*.py"]
    diff = subprocess.run(
        git,
        cwd=root,
        capture_output=True,
        encoding="utf-8",
        check=True,
        timeout=GIT_TIMEOUT,
    )
    lines: dict[str, set[int]] = {}
    for text in diff.stdout.splitlines():
        if text.startswith("+++ "):
            lines.setdefault(text[4:], set())
        elif hunk := re.match(r"@@ -\S+ \+(\d+),?(\d*)", text):
            start = int(hunk[1])
            [*lines.values()][-1].update(range(start, start + int(hunk[2] or 1)))
    left_out = [*collected(root), "conftest.py"]
    return {
        path: numbers
        for path, numbers in lines.items()
        if not fnmatchcase(path, CASES)
        and not any(fnmatchcase(Path(path).name, name) for name in left_out)
    }


def sites(node: ast.AST, function: str) -> Iterator[Site]:
    declares = isinstance(node, ast.Call) and ast.unparse(node.func) == "command"
    for field, value in ast.iter_fields(node):
        for child in cast(list[object], value) if isinstance(value, list) else [value]:
            if declares and isinstance(child, ast.keyword) and child.arg == "example":
                continue
            if isinstance(child, Node):
                yield function, node, field, child
            if isinstance(child, ast.AST):
                named = isinstance(child, ast.FunctionDef | ast.ClassDef)
                inner = f"{function}.{child.name}" if named else function
                yield from sites(child, inner.removeprefix("<module>."))


def removals(parent: ast.AST, field: str, node: ast.AST) -> Iterator[ast.AST]:
    bare = isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
    simple = isinstance(node, ast.stmt) and not hasattr(node, "body")
    if simple and not bare and not isinstance(node, ast.Pass):
        yield ast.Pass()
    if isinstance(parent, ast.withitem) and field == "context_expr":
        if not parent.optional_vars:
            yield NO_CONTEXT
    if isinstance(parent, ast.ExceptHandler) and field == "type":
        yield ast.Tuple([], ast.Load())
    if isinstance(parent, ast.If | ast.While | ast.IfExp) and node is parent.test:
        if not isinstance(node, ast.Constant):
            yield from (ast.Constant(True), ast.Constant(False))
    if field in ("ifs", "guard"):
        yield ast.Constant(True)
    if isinstance(node, ast.BoolOp):
        for i in range(len(node.values)):
            yield ast.BoolOp(node.op, [*node.values[:i], *node.values[i + 1 :]])


def swaps(node: ast.AST) -> Iterator[ast.AST]:
    if isinstance(node, ast.Compare):
        for i, op in enumerate(node.ops):
            ops = [*node.ops[:i], SWAP[type(op)](), *node.ops[i + 1 :]]
            yield ast.Compare(node.left, ops, node.comparators)
    if isinstance(node, ast.Constant) and isinstance(node.value, bool):
        yield ast.Constant(not node.value)
    elif isinstance(node, ast.Constant) and isinstance(node.value, int | float):
        yield ast.Constant(node.value + 1)


def entries(field: str, node: ast.AST, lines: set[int]) -> Iterator[ast.AST]:
    if isinstance(node, ast.Dict):
        for i, value in enumerate(node.values):
            if value.lineno in lines:
                keys = [*node.keys[:i], *node.keys[i + 1 :]]
                yield ast.Dict(keys, [*node.values[:i], *node.values[i + 1 :]])
    if isinstance(node, ast.Tuple | ast.List | ast.Set):
        constants = all(isinstance(element, ast.Constant) for element in node.elts)
        read = isinstance(node, ast.Tuple) and isinstance(node.ctx, ast.Load)
        if constants or (read and field != "slice"):
            for i, element in enumerate(node.elts):
                if element.lineno in lines:
                    smaller = copy.copy(node)
                    smaller.elts = [*node.elts[:i], *node.elts[i + 1 :]]
                    yield smaller


def calls(parent: ast.AST, field: str, node: Node) -> Iterator[ast.AST]:
    if field == "args":
        func = cast(ast.Call, parent).func
        sole = (node.lineno, node.col_offset) == (func.end_lineno, func.end_col_offset)
        yield ast.Tuple([]) if sole else NO_ARGUMENTS.args[0]
    if field == "keywords":
        yield NO_ARGUMENTS.keywords[0]
    if isinstance(node, ast.Call) and not isinstance(parent, ast.Expr):
        if isinstance(node.func, ast.Attribute):
            yield node.func.value
        elif ast.unparse(node.func) == "sorted":
            yield ast.Call(LIST, [node.args[0]], [])


def subpatterns(node: Node) -> Iterator[ast.AST]:
    if isinstance(node, ast.MatchClass):
        for i in range(len(node.kwd_attrs)):
            names = [*node.kwd_attrs[:i], *node.kwd_attrs[i + 1 :]]
            kept = [*node.kwd_patterns[:i], *node.kwd_patterns[i + 1 :]]
            yield ast.MatchClass(node.cls, node.patterns, names, kept)
    if isinstance(node, ast.MatchMapping):
        for i in range(len(node.keys)):
            keys = [*node.keys[:i], *node.keys[i + 1 :]]
            kept = [*node.patterns[:i], *node.patterns[i + 1 :]]
            yield ast.MatchMapping(keys, kept, node.rest)


def alternatives(bounds: list[int]) -> list[tuple[int, int]]:
    if len(bounds) < 3:
        return []
    return [(bounds[0], bounds[1] + 1), *pairwise(bounds[1:])]


def quantified(pattern: str, start: int, end: int) -> tuple[int, int]:
    after = QUANTIFIER.match(pattern, end)
    return start, after.end() if after else end


def cuts(pattern: str) -> list[tuple[int, int]]:
    found: list[tuple[int, int]] = []
    groups = [[0]]
    bracket: list[tuple[int, int]] = []
    for symbol in SYMBOL.finditer(pattern):
        text, span = symbol[0], symbol.span()
        if bracket and text != "]":
            bracket.append(span)
        elif bracket:
            opening, *members = bracket
            found += members if len(members) > 1 else []
            found.append(quantified(pattern, opening[0], span[1]))
            bracket = []
        elif text[0] == "[":
            bracket = [span]
        elif ATOM.fullmatch(text):
            found.append(quantified(pattern, *span))
        elif text[0] == "(":
            groups.append([span[1]])
        elif text == "|":
            groups[-1].append(span[0])
        elif text == ")" and len(groups) > 1:
            found += alternatives([*groups.pop(), span[0]])
    return found + alternatives([*groups[0], len(pattern)])


def fstring_parts(pattern: ast.JoinedStr) -> Iterator[ast.AST]:
    for i, value in enumerate(pattern.values):
        if isinstance(value, ast.Constant):
            text = cast(str, value.value)
            for start, end in cuts(text):
                cut = ast.Constant(text[:start] + text[end:])
                values = [*pattern.values[:i], cut, *pattern.values[i + 1 :]]
                yield ast.JoinedStr(values)


def parts(parent: ast.AST, node: Node) -> Iterator[ast.AST]:
    if isinstance(parent, ast.Call) and ast.unparse(parent.func).startswith("re."):
        pattern = node.value if isinstance(node, ast.Constant) else None
        if isinstance(pattern, str) and parent.args[:1] == [node]:
            for start, end in cuts(pattern):
                yield ast.Constant(pattern[:start] + pattern[end:])
        if isinstance(node, ast.JoinedStr) and parent.args[:1] == [node]:
            yield from fstring_parts(node)


def mutant(source: bytes, node: Node, new: str) -> bytes:
    lines = source.splitlines(keepends=True)
    last, end_col = cast(tuple[int, int], (node.end_lineno, node.end_col_offset))
    start = sum(map(len, lines[: node.lineno - 1])) + node.col_offset
    end = sum(map(len, lines[: last - 1])) + end_col
    return source[:start] + new.encode() + source[end:]


@contextmanager
def defer_interrupt() -> Generator[Callable[[], AbstractContextManager[None]]]:
    pending = immediate = False

    def stop(_signum: int, _frame: object) -> None:
        nonlocal pending
        if immediate:
            raise KeyboardInterrupt
        pending = True

    @contextmanager
    def allow() -> Generator[None]:
        nonlocal immediate
        immediate = True
        try:
            if pending:
                raise KeyboardInterrupt
            yield
        finally:
            immediate = False

    before = {s: signal.signal(s, stop) for s in (signal.SIGINT, signal.SIGTERM)}
    try:
        yield allow
    finally:
        for s, handler in before.items():
            signal.signal(s, handler)
    if pending:
        raise KeyboardInterrupt


def run(args: list[str]) -> int:
    if args[0] == "--pytest":
        return TEST_FAILED if subprocess.Popen(args[1:]).wait() else 0
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    return main(Path.cwd(), args[0])


def children() -> set[int]:
    return set(map(int, Path("/proc/thread-self/children").read_text("utf-8").split()))


@contextmanager
def adopt() -> Generator[set[int]]:
    prctl = ctypes.CDLL(None).prctl

    def configure(option: int, value: object) -> None:
        if prctl(option, value, 0, 0, 0):
            raise OSError("cannot configure child adoption for pytest")

    before = ctypes.c_int()
    configure(GET_CHILD_SUBREAPER, ctypes.byref(before))
    configure(SET_CHILD_SUBREAPER, 1)
    try:
        yield children()
    finally:
        configure(SET_CHILD_SUBREAPER, before.value)


def isolate(process: subprocess.Popen[bytes]) -> WindowsJob:
    try:
        job = windows_job(process.pid)
        if job is None:
            raise OSError("Windows refused the job for pytest")
        let_run(process.pid)
        return job
    except BaseException:
        process.kill()
        process.wait(timeout=TESTS_TIMEOUT)
        raise


def pause(remaining: float) -> None:
    if remaining <= 0:
        raise TimeoutError("programs started by pytest are still running")
    time.sleep(min(0.01, remaining))


def wait_until(process: subprocess.Popen[bytes], deadline: float) -> int:
    return process.wait(timeout=max(0.0, deadline - time.monotonic()))


def stop_supervisor(process: subprocess.Popen[bytes], deadline: float) -> None:
    process.terminate()
    try:
        code = wait_until(process, deadline - TESTS_TIMEOUT / 2)
    except subprocess.TimeoutExpired:
        terminate(-process.pid)
        wait_until(process, deadline)
        raise
    if code not in (0, TEST_FAILED, -signal.SIGTERM):
        raise RuntimeError("pytest supervision failed")


def finish(process: subprocess.Popen[bytes], target: WindowsJob | set[int]) -> None:
    deadline = time.monotonic() + TESTS_TIMEOUT
    if isinstance(target, set):
        try:
            stop_supervisor(process, deadline)
        finally:
            left = children() - target
            while left:
                for pid in left:
                    terminate(pid)
                    os.waitpid(pid, WNOHANG)
                if left := children() - target:
                    pause(deadline - time.monotonic())
        return
    target.end()
    wait_until(process, deadline)
    counts = (ctypes.c_uint32 * 12)()
    query = ctypes.WinDLL("kernel32").QueryInformationJobObject
    while query(target.handle, JOB_ACCOUNTING, counts, ctypes.sizeof(counts), None):
        remaining = deadline - time.monotonic()
        if remaining >= 0 and not counts[ACTIVE_PROCESSES]:
            return
        pause(remaining)
    raise ctypes.WinError()


def failure(root: Path, tests: list[Path]) -> bytes | None:
    if not tests:
        return None
    pytest = [sys.executable, "-B", "-m", "pytest", "-x", "--timeout=10", *tests]
    windows = sys.platform == "win32"
    supervisor = [] if windows else [sys.executable, "-B", __file__, "--pytest"]
    with (
        defer_interrupt() as allow,
        tempfile.TemporaryFile() as output,
        nullcontext() if windows else adopt() as prior,
    ):
        process = subprocess.Popen(
            [*supervisor, *pytest],
            cwd=root,
            stdout=output,
            stderr=subprocess.STDOUT,
            start_new_session=not windows,
            creationflags=CREATE_SUSPENDED if windows else 0,
        )
        target = isolate(process) if prior is None else prior
        try:
            with allow():
                process.wait(timeout=TESTS_TIMEOUT)
        except subprocess.TimeoutExpired:
            return f"the tests ran past {TESTS_TIMEOUT:.0f} s\n".encode()
        finally:
            finish(process, target)
        output.seek(0)
        return output.read() if process.returncode else None


def shown(line: str) -> str:
    sys.stdout.buffer.write(f"{line}\n".encode())
    sys.stdout.buffer.flush()
    return line


def catalog_covers(root: Path, path: str) -> bool:
    with open(root / "kinds.toml", "rb") as file:
        kinds = {kind["name"]: kind for kind in tomllib.load(file)["kind"]}
    return any(fnmatchcase(path, each) for each in kinds["catalog"]["paths"])


def survivors(
    root: Path, path: str, lines: set[int], equivalent: set[tuple[str, str, str]]
) -> list[str]:
    file = root / path
    source = file.read_bytes()
    folders = [root / folder for folder in Path(path).parents]
    if catalog_covers(root, path):
        folders.append(root / CONFORMANCE)
    names = collected(root)
    tests = [
        test
        for folder in folders
        for test in sorted({p for name in names for p in folder.glob(name)})
    ]
    if (output := failure(root, tests)) is not None:
        sys.stderr.buffer.write(output)
        return [shown(f"{path}: the tests the check runs for it fail with no change")]
    found: list[str] = []
    for function, parent, field, node in sites(ast.parse(source), "<module>"):
        made = [
            *removals(parent, field, node),
            *swaps(node),
            *entries(field, node, lines),
            *calls(parent, field, node),
            *subpatterns(node),
            *parts(parent, node),
        ]
        for new in map(ast.unparse, made):
            change = f"{ast.unparse(node)} -> {new}"
            touched = lines & set(range(node.lineno, cast(int, node.end_lineno) + 1))
            if touched and (path, function, change) not in equivalent:
                file.write_bytes(mutant(source, node, new))
                if failure(root, tests) is None:
                    found.append(shown(f"{path}:{node.lineno}: {function}: {change}"))
    return found


def copied(root: Path, into: Path) -> Path:
    git = ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"]
    listed = subprocess.run(git, cwd=root, capture_output=True, timeout=GIT_TIMEOUT)
    built = [each.relative_to(root) for glob in BUILT for each in root.glob(glob)]
    for name in [*listed.stdout.decode().split("\0"), *built]:
        if (root / name).is_file():
            (into / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / name, into / name)
    return into


def equivalents(file: Path) -> set[tuple[str, str, str]]:
    if not file.is_file():
        return set()
    mutants = tomllib.loads(file.read_text("utf-8")).get("mutant", [])
    return {(m["file"], m["function"], m["change"]) for m in mutants}


def main(root: Path, base: str) -> int:
    central = equivalents(root / "tools" / "mutation" / "equivalent.toml")
    survived = False
    for path, numbers in changed(root, base).items():
        equivalent = central | equivalents(root / Path(path).parent / "equivalent.toml")
        with (
            defer_interrupt() as allow,
            tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder,
            allow(),
        ):
            left = survivors(copied(root, Path(folder)), path, numbers, equivalent)
            survived |= bool(left)
    return 1 if survived else 0


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
