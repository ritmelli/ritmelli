import tomllib
from collections.abc import Iterator
from dataclasses import MISSING, fields, is_dataclass
from importlib.resources import files
from string import Formatter
from types import NoneType, UnionType
from typing import Any, Literal, Union, get_args, get_origin, get_type_hints

from ritmelli.kernel.command import Registry
from ritmelli.kernel.message import Message


def _type(kind: Any, types: dict[str, Any]) -> str:
    origin, args = get_origin(kind), get_args(kind)
    if origin in (Union, UnionType):
        return " | ".join(_type(each, types) for each in args)
    if origin is Literal:
        return f"Literal[{', '.join(map(repr, args))}]"
    if origin is tuple:
        return f"tuple[{_type(args[0], types)}, ...]"
    name = "None" if kind is NoneType else kind.__name__
    if kind is not Message and is_dataclass(kind):
        types.setdefault(kind.__module__.split(".")[2], {})[name] = _fields(kind, types)
    return name


def _fields(kind: Any, types: dict[str, Any]) -> dict[str, Any]:
    found, hints = dict[str, dict[str, Any]](), get_type_hints(kind)
    for each in fields(kind):
        about = found[each.name] = {"type": _type(hints[each.name], types)}
        if each.default is not MISSING:
            about["default"] = repr(each.default)
        if "to" in each.metadata:
            about["shown"] = sorted(role.value for role in each.metadata["to"])
        if "unseen" in each.metadata:
            about["unseen"] = each.metadata["unseen"]
    return found


def _messages(packages: set[str]) -> Iterator[tuple[str, dict[str, Any]]]:
    for package in sorted(packages):
        toml = files(package).joinpath("messages.toml")
        texts = tomllib.loads(toml.read_text("utf-8")) if toml.is_file() else {}
        for key, text in texts.items():
            params = [name for _, name, _, _ in Formatter().parse(text["en"]) if name]
            yield key, {"params": params, "en": text["en"], "pt": text["pt"]}


def contract(registry: Registry, /) -> dict[str, Any]:
    types: dict[str, Any] = {}
    commands = {
        name: {
            "feature": kind.__module__.split(".")[2],
            "file": "/".join(kind.__module__.split(".")[1:]) + ".py",
            "roles": sorted(role.value for role in kind.ROLES),
            "args": _fields(kind, types),
            "example": kind.EXAMPLE,
            "timeout": kind.TIMEOUT,
            "filled": hasattr(kind, "apply"),
        }
        for name, kind in registry.commands.items()
    }
    slices = {k.__module__.split(".")[2]: _fields(k, types) for k in registry.slices}
    owners = [*registry.commands.values(), *registry.slices]
    packages = {"ritmelli.kernel", *(k.__module__.rpartition(".")[0] for k in owners)}
    made = {"protocol": 0, "api": 2, "commands": commands, "slices": slices}
    return made | {"types": types, "messages": dict(_messages(packages))}
