import ast
import re
from pathlib import Path

PYTEST_INI = Path(__file__).resolve().parents[2] / "pytest.ini"
TESTS = re.findall("python_files = (.+)", PYTEST_INI.read_text("utf-8"))[0].split()
WAITING = ("run", "call", "check_call", "check_output")
SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
READS = ("read", "readline", "readlines")
MESSAGE = (
    "subprocess.{} with no timeout=: a child process that stalls holds the step until"
    " the job ends, and a local run for good. Give it a timeout."
)
PIPE_READ = (
    "a read of a pipe of subprocess.Popen with no time limit: a child that prints"
    " nothing and does not exit holds the step for good. Read it in a thread and wait"
    " with a timeout."
)


def unlimited(call: ast.Call) -> str | None:
    if not isinstance(call.func, ast.Attribute):
        return None
    named = ast.unparse(call.func.value) == "subprocess" and call.func.attr in WAITING
    given = [keyword.arg for keyword in call.keywords]
    return call.func.attr if named and "timeout" not in given else None


def bare(value: ast.expr) -> str:
    if isinstance(value, ast.Call) and ast.unparse(value.func) in ("cast", "iter"):
        return bare(value.args[-1 if ast.unparse(value.func) == "cast" else 0])
    return ast.unparse(value).removesuffix(".readline")


def pipe_reads(scope: ast.AST) -> set[int]:
    for node in (own := list(ast.iter_child_nodes(scope))):
        own += [] if isinstance(node, SCOPES) else ast.iter_child_nodes(node)
    withs = [n for n in own if isinstance(n, ast.withitem)]
    pairs = [(n.optional_vars, n.context_expr) for n in withs]
    pairs += [(t, n.value) for n in own if isinstance(n, ast.Assign) for t in n.targets]
    pairs += [(n.target, n.value) for n in own if isinstance(n, ast.AnnAssign)]
    bound = {t.id: v for t, v in pairs if isinstance(t, ast.Name) and v}
    popens = [t for t, v in bound.items() if bare(v).startswith("subprocess.Popen(")]
    pipes = {f"{name}.{pipe}" for name in popens for pipe in ("stdout", "stderr")}
    pipes |= {name for name, v in bound.items() if bare(v) in pipes}
    calls = [n for n in own if isinstance(n, ast.Call)]
    funcs = [c.func for c in calls]
    parts = [f.value for f in funcs if isinstance(f, ast.Attribute) and f.attr in READS]
    parts += [c.args[0] for c in calls if ast.unparse(c.func) == "next"]
    parts += [n.iter for n in own if isinstance(n, ast.For | ast.comprehension)]
    return {n.lineno for n in parts if bare(n) in pipes}


def check(path: Path, tree: ast.Module, _source: str) -> list[tuple[int, str]]:
    if any(map(path.match, TESTS)):
        return []
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)]
    found = [(c.lineno, MESSAGE.format(name)) for c in calls if (name := unlimited(c))]
    scopes = [node for node in ast.walk(tree) if isinstance(node, SCOPES)]
    return found + [(n, PIPE_READ) for scope in scopes for n in pipe_reads(scope)]
