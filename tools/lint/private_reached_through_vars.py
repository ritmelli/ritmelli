import ast
from pathlib import Path

OWN = ("self", "cls")
MESSAGE = (
    "a private name reached through vars() or __dict__, where SLF001 and pyright"
    " do not look, and its value is Any. Take a public path, or check what it does."
)


def private(key: str) -> bool:
    return key.startswith("_") and not key.endswith("__")


def check(_path: Path, tree: ast.Module, _source: str) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        match node:
            case ast.Subscript(
                value=ast.Call(func=ast.Name(id="vars"), args=[owner])
                | ast.Attribute(value=owner, attr="__dict__"),
                slice=ast.Constant(value=str(key)),
            ):
                if private(key) and ast.unparse(owner) not in OWN:
                    found.append((node.lineno, MESSAGE))
            case _:
                pass
    return found
