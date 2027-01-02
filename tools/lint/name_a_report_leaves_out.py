import ast
import re
from pathlib import Path

PYTEST_INI = (ROOT := Path(__file__).parents[2]) / "pytest.ini"
TESTS = re.findall("python_files = (.+)", PYTEST_INI.read_bytes().decode())[0].split()
PLACES = "PLACES of reports/allowlist.py"
PROCESSES = "PROCESSES of reports/allowlist.py"
TYPES = "TYPES_OF_A_CHILD of reports/trace.py"
IN_A_CHILD = ("child.py", "ports/session/*", "ports/onnx/*", "ritmelli/update/*")
MESSAGE = "{} is not in {}, so a report leaves it out or says other. Add it there."


def listed(where: str) -> set[str]:
    name, file = where.split(" of ")
    body = ast.parse((ROOT / "src/ritmelli" / file).read_bytes()).body
    [found] = [n for n in body if re.match(rf"{name}(:.+)? = ", ast.unparse(n))]
    *_, value = ast.iter_child_nodes(found)
    parts = [node.value for node in ast.walk(value) if isinstance(node, ast.Constant)]
    return {"", *(word for part in parts for word in str(part).split())}


LISTS = {where: listed(where) for where in (PLACES, PROCESSES, TYPES)}


def text(node: ast.expr | None, known: dict[str, ast.expr | None]) -> str:
    value = known.get(node.id) if isinstance(node, ast.Name) else node
    return str(value.value) if isinstance(value, ast.Constant) else ""


def place(call: ast.Call, known: dict[str, ast.expr | None]) -> str:
    given = {k.arg: k.value for k in call.keywords if ast.unparse(k.value) != "None"}
    match ast.unparse(call.func).split(".")[-1], call.args, given:
        case ("fault", [_, where], _) | ("Thread", _, {"name": where}):
            return text(where, known)
        case "Thread", _, {"target": ast.Attribute(attr=method)}:
            return method
        case "Thread", _, {"target": ast.Name(id=name)} if name in known:
            return name
        case _:
            return ""


def check(path: Path, tree: ast.Module, _source: str) -> list[tuple[int, str]]:
    if not path.is_relative_to("src/ritmelli") or any(map(path.match, TESTS)):
        return []
    nodes = list(ast.walk(tree))
    constants = [n for n in tree.body if isinstance(n, ast.Assign | ast.AnnAssign)]
    known = {re.split(r"\W", ast.unparse(n))[0]: n.value for n in constants}
    owned = {m for n in nodes if isinstance(n, ast.ClassDef) for m in n.body}
    known |= {n.name: None for n in {*nodes} - owned if isinstance(n, ast.FunctionDef)}
    hits = [(n, place(n, known), PLACES) for n in nodes if isinstance(n, ast.Call)]
    tables = [n for n in nodes if isinstance(n, ast.Dict)]
    pairs = [(n.keys[i], value) for n in tables for i, value in enumerate(n.values)]
    modes = [value for key, value in pairs if text(key, known).startswith("--")]
    hits += [(n, text(n, known), PROCESSES) for n in modes]
    raised = [(n, b) for n in nodes if isinstance(n, ast.ClassDef) for b in n.bases]
    errors = [n for n, b in raised if ast.unparse(b).endswith(("Error", "Exception"))]
    hits += [(n, n.name, TYPES) for n in errors if any(map(path.match, IN_A_CHILD))]
    return [(n.lineno, MESSAGE.format(s, w)) for n, s, w in hits if s not in LISTS[w]]
