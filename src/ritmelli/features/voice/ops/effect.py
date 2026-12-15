import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from ritmelli.features.voice.state import EffectLook


@dataclass(frozen=True)
class Stage:
    kind: str
    numbers: Mapping[str, float]


@dataclass(frozen=True)
class VoiceEffectDefinition:
    id: str
    order: int
    group: str
    name_pt: str
    name_en: str
    desc_pt: str
    desc_en: str
    compensation_db: float
    stages: tuple[Stage, ...]
    extra: tuple[Stage, ...]
    look: EffectLook | None


def effect(text: str, name: str, /) -> VoiceEffectDefinition:
    try:
        table: dict[str, Any] = {"stage": [], "extra": [], **tomllib.loads(text)}
    except tomllib.TOMLDecodeError as error:
        raise ValueError(f"{name}: {error}") from error
    match table:
        case {
            "order": int(order),
            "group": "radio" | "ambiente" | "personagem" as group,
            "compensation_db": int() | float() as db,
            "name": {"pt": str(pt), "en": str(en), **names},
            "desc": {"pt": str(desc_pt), "en": str(desc_en), **descs},
            "stage": [*stages],
            "extra": [*extra],
            **rest,
        } if (
            not names
            and not descs
            and {*rest} <= {"look"}
            and bool not in {type(order), type(db)}
        ):
            chain = tuple(_stage(each, name) for each in stages)
            after = tuple(_stage(each, name) for each in extra)
            look = _look(rest["look"], name) if "look" in rest else None
            return VoiceEffectDefinition(
                name, order, group, pt, en, desc_pt, desc_en, db, chain, after, look
            )
        case _:
            raise ValueError(f"{name}: out of the shape that effects/README.md gives")


def _stage(table: Any, name: str) -> Stage:
    match table:
        case {"kind": str(kind), **numbers} if all(
            type(number) in {int, float} for number in numbers.values()
        ):
            return Stage(kind, MappingProxyType(numbers))
        case _:
            raise ValueError(f"{name}: a stage holds a kind and numbers: {table}")


def _look(table: Any, name: str) -> EffectLook:
    match table:
        case {"icon": str(icon), **rest} if icon and not rest:
            return EffectLook(icon)
        case _:
            raise ValueError(
                f"{name}: a look out of the shape that effects/README.md gives: {table}"
            )
