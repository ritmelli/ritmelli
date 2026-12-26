from collections.abc import Mapping
from dataclasses import dataclass, field, fields, is_dataclass
from typing import Any, NewType, get_args, get_type_hints

from ritmelli.kernel.roles import Role

LocalPath = NewType("LocalPath", str)
SLICES: set[type[object]] = set()


def shown[T](default: T, /, *, to: set[Role]) -> T:
    return field(default=default, metadata={"to": to})


def unseen[T](default: T, /) -> T:
    return field(default=default, metadata={"unseen": True})


def _holds_a_path(kind: object, walked: frozenset[object]) -> bool:
    if kind is LocalPath:
        return True
    if kind in walked:
        return False
    inner = get_type_hints(kind).values() if is_dataclass(kind) else get_args(kind)
    return any(_holds_a_path(each, walked | {kind}) for each in inner)


def slice_[T: type[object]](cls: T, /) -> T:
    kind: object = cls
    own = vars(cls).get("__dataclass_params__")
    if own is None or not own.frozen or not is_dataclass(kind):
        raise TypeError(
            f"{cls.__name__} is not a frozen dataclass."
            " Write @dataclass(frozen=True) right under @slice_."
        )
    hints = get_type_hints(cls)
    for each in fields(kind):
        if "to" in each.metadata and _holds_a_path(hints[each.name], frozenset()):
            raise TypeError(
                f"{cls.__name__}.{each.name}: a local path is never shown."
                " Leave the field unmarked: only the pc sees it."
            )
    SLICES.add(cls)
    return cls


@dataclass(frozen=True)
class State:
    slices: Mapping[type[object], Any] = field(default_factory=dict[type[object], Any])

    def __getitem__[S](self, kind: type[S], /) -> S:
        found = self.slices.get(kind)
        return found if isinstance(found, kind) else kind()

    def put(self, part: object, /) -> "State":
        return State({**self.slices, type(part): part})


def visible(state: State, role: Role) -> dict[str, dict[str, object]]:
    return {
        type(part).__module__.split(".")[2]: {
            each.name: getattr(part, each.name)
            for each in fields(part)
            if "unseen" not in each.metadata
            and (role is Role.PC or role in each.metadata.get("to", ()))
        }
        for part in state.slices.values()
    }
