from collections.abc import Callable, Mapping, Sized
from functools import cache
from typing import Any, NamedTuple

import ritmelli.features
from ritmelli.audio.core.meters import Meter
from ritmelli.features.playback.ops.origin_of import origin_of
from ritmelli.features.playback.state import Track
from ritmelli.features.voice.ops.effects import effects
from ritmelli.features.voice.ops.pedal import PEDAL
from ritmelli.kernel import Message, Role, State
from ritmelli.kernel.command import Registry, discover
from ritmelli.kernel.contract import contract
from ritmelli.kernel.state import visible

NONE = "none"

type FieldValue = bool | int | str
type Rule = Callable[[Any], FieldValue | None]


def _as_it_is(value: FieldValue) -> FieldValue:
    return value


def _how_many(value: Sized) -> int:
    return len(value)


def _is_there(value: object) -> bool:
    return value is not None


def _voice_effect(chosen: str) -> str | None:
    known = {NONE, PEDAL, *(each.id for each in effects())}
    return chosen if chosen in known else None


@cache
def registry_with_contract() -> tuple[Registry, dict[str, Any]]:
    """Made once: it takes too long beside the sound."""
    registry = discover(ritmelli.features)
    return registry, contract(registry)


def _error(error: Message | None) -> str | None:
    if error is None:
        return NONE
    return error.key if error.key in registry_with_contract()[1]["messages"] else None


def _origin(track: Track | None) -> str | None:
    if track is None:
        return NONE
    origin = origin_of(track)
    return origin and f"{origin} {'similar' if track.similar else 'chosen'}"


RULES: Mapping[str, Rule] = {
    "autoplay.on": _as_it_is,
    "autoplay.asking_similar": _as_it_is,
    "autoplay.refused": _how_many,
    "autoplay.failed_lookups": _how_many,
    "devices.active_mic": _is_there,
    "devices.active_headphones": _is_there,
    "devices.inputs": _how_many,
    "devices.outputs": _how_many,
    "devices.reader_lost": _as_it_is,
    "devices.reader_reopens": _as_it_is,
    "devices.list_reopens": _as_it_is,
    "devices.silent_warned": _how_many,
    "library.shelf": _how_many,
    "library.downloads": _how_many,
    "library.unread": _how_many,
    "library.analyzing": _is_there,
    "library.youtube_down": _as_it_is,
    "mix.monitor": _as_it_is,
    "mix.auto_level": _as_it_is,
    "mix.ducked": _is_there,
    "pairing.phones": _how_many,
    "pairing.home_url": _is_there,
    "pairing.online": _how_many,
    "playback.track": _origin,
    "playback.status": _as_it_is,
    "playback.error": _error,
    "playback.repeat": _as_it_is,
    "playback.starting": _as_it_is,
    "playback.load_sent": _as_it_is,
    "queue.items": _how_many,
    "queue.history": _how_many,
    "queue.shuffle": _as_it_is,
    "queue.stopped_empty": _as_it_is,
    "queue.retrying": _is_there,
    "queue.retries": _as_it_is,
    "transition.coming": _is_there,
    "transition.stage": _as_it_is,
    "voice.muted": _as_it_is,
    "voice.monitor": _as_it_is,
    "voice.effect": _voice_effect,
    "voice.pedal": _is_there,
    "voice.rate": _as_it_is,
    "voice.asked": _is_there,
    "window.closing": _as_it_is,
    "window.chromeless": _as_it_is,
    "window.maximized": _as_it_is,
}


def _sound(meter: Meter | None) -> dict[str, float]:
    if meter is None:
        return {}
    read = {
        "ring": meter.ring,
        "readers": meter.readers,
        "headroom_min_ms": meter.headroom_min_ms,
        "dry_outs": meter.dry_outs,
        "lap_max_ms": meter.lap_max_ms,
    }
    return {name: value for name, value in read.items() if value is not None}


class Outline(NamedTuple):
    """The state of the app with no content. `fields` holds what RULES lets out, by
    `<feature>.<field>`. Of the fields the pc sees, one with no rule, or with a value
    its rule does not know, stays out and counts in `left_out`. `sound` is the health of
    the ring, never a level: the one of the microphone is the voice of the person."""

    fields: Mapping[str, FieldValue]
    sound: Mapping[str, float]
    left_out: int

    @classmethod
    def of(cls, state: State, meter: Meter | None, /) -> "Outline":
        seen = {
            f"{feature}.{name}": value
            for feature, part in visible(state, Role.PC).items()
            for name, value in part.items()
        }
        ruled = {name: RULES[name](seen[name]) for name in seen if name in RULES}
        fields = {name: kept for name, kept in ruled.items() if kept is not None}
        return cls(fields, _sound(meter), len(seen) - len(fields))
