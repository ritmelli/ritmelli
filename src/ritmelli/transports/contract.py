import ast
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import ritmelli.features
from ritmelli.kernel import Role
from ritmelli.kernel.command import discover
from ritmelli.kernel.contract import contract

UNKNOWN = 2
SCALARS = {
    "str": "string",
    "int": "number",
    "float": "number",
    "bool": "boolean",
    "None": "null",
}
MESSAGE = """export interface Message {
  readonly key: string;
  readonly params: Readonly<Record<string, string | Message>>;
  readonly text: string;
}
"""


def caps(built: dict[str, Any], role: Role, /) -> list[str]:
    commands = built["commands"].items()
    return sorted(name for name, about in commands if role.value in about["roles"])


def _lines(entries: dict[str, dict[str, Any]]) -> str:
    text = ""
    for name, about in entries.items():
        pairs = ", ".join(f"{key} = {json.dumps(each)}" for key, each in about.items())
        text += f"{name} = {{{pairs}}}\n"
    return text


def catalog(built: dict[str, Any], /) -> dict[str, str]:
    tables: list[tuple[str, str, str]] = []
    for name, about in built["commands"].items():
        args = {f"args.{arg}": each for arg, each in about["args"].items()}
        roles = f"roles = {json.dumps(about['roles'])}\n"
        tables.append((about["feature"], f"command.{name}", roles + _lines(args)))
    for feature, fields in built["slices"].items():
        tables.append((feature, "slice", _lines(fields)))
    for feature, declared in built["types"].items():
        for name, fields in declared.items():
            tables.append((feature, f"type.{name}", _lines(fields)))
    texts: dict[str, list[str]] = {}
    for feature, header, body in sorted(tables):
        texts.setdefault(feature, []).append(f"[{header}]\n{body}")
    return {feature: "\n".join(each) for feature, each in texts.items()}


def _owners(built: dict[str, Any], /) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for feature, declared in built["types"].items():
        for name in declared:
            found.setdefault(name, []).append(feature)
    return found


def _ts(node: ast.expr, prefix: dict[str, str]) -> str:
    match node:
        case ast.BinOp(left, ast.BitOr(), right):
            return f"{_ts(left, prefix)} | {_ts(right, prefix)}"
        case ast.Subscript(ast.Name("Literal")):
            values = ast.literal_eval(ast.unparse(node).removeprefix("Literal"))
            return " | ".join(map(json.dumps, values))
        case ast.Subscript(ast.Name("tuple"), ast.Tuple([item, _])):
            return f"readonly {_ts(item, prefix)}[]"
        case _:
            name = ast.unparse(node)
            return SCALARS.get(name) or prefix.get(name, "") + name


def _member(
    name: str, optional: bool, about: dict[str, Any], prefix: dict[str, str]
) -> str:
    kind = _ts(ast.parse(about["type"], mode="eval").body, prefix)
    return f"{name}{'?' if optional else ''}: {kind}"


def typescript(built: dict[str, Any], /) -> str:
    prefix = {n: f[0].title().replace("_", "") for n, f in _owners(built).items()}
    lines = [MESSAGE, "export interface Commands {"]
    for name, about in built["commands"].items():
        args = [_member(a, "default" in e, e, prefix) for a, e in about["args"].items()]
        shape = f"{{{'; '.join(args)}}}" if args else "Record<string, never>"
        lines.append(f"  {name}: {{args: {shape}}};")
    lines += ["}", "", "export interface State {"]
    for feature, fields in built["slices"].items():
        seen = [
            _member(f"readonly {f}", "phone" not in e.get("shown", ()), e, prefix)
            for f, e in fields.items()
            if "unseen" not in e
        ]
        lines.append(f"  readonly {feature}?: {{{'; '.join(seen)}}};")
    lines.append("}")
    for declared in built["types"].values():
        for name, fields in declared.items():
            inner = [
                _member(f"readonly {f}", False, e, prefix) for f, e in fields.items()
            ]
            lines += [
                "",
                f"export interface {prefix[name]}{name} {{{'; '.join(inner)}}}",
            ]
    return "\n".join(lines) + "\n"


def main(args: Sequence[str]) -> int:
    built = contract(discover(ritmelli.features))
    match list(args):
        case ["--list"]:
            for name, about in sorted(built["commands"].items()):
                print(name, about["file"], " ".join(about["roles"]), sep="  ")
        case ["--catalog", folder]:
            for feature, text in catalog(built).items():
                Path(folder, f"{feature}.toml").write_text(text, "utf-8", newline="\n")
        case ["--types", file]:
            if twice := [(n, f) for n, f in _owners(built).items() if len(f) > 1]:
                for name, each in twice:
                    print(f"{name} is declared in {' and '.join(each)}: rename one")
                return 1
            Path(file).write_text(typescript(built), "utf-8")
        case [file] if not file.startswith("--"):
            Path(file).write_text(json.dumps(built), encoding="utf-8")
        case _:
            return UNKNOWN
    return 0
