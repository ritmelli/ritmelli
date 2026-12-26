from collections.abc import Mapping
from dataclasses import is_dataclass, replace
from types import UnionType
from typing import Any, Literal, Union, get_args, get_origin, get_type_hints

import ritmelli.features
from ritmelli.audio.mock import meter
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.mix.state import MixState
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.voice.state import VoiceState
from ritmelli.kernel import Message, Role, State
from ritmelli.kernel.command import discover
from ritmelli.kernel.state import visible
from ritmelli.reports.outline import RULES, Outline

SLICES = discover(ritmelli.features).slices
SECRETS = (
    "Nome Secreto",
    "busca secreta",
    "https://youtu.be/dQw4w9WgXcQ",
    "dQw4w9WgXcQ",
    "Microfone Secreto (USB)",
    "fulano",
    r"C:\Users\fulano\Music\Nome Secreto.m4a",
    "tok_segredo",
)
NUMBERS_THAT_LEAVE = {
    "devices.reader_reopens",
    "devices.list_reopens",
    "queue.retries",
    "voice.rate",
}


def planted(kind: Any, text: str, number: int) -> Any:
    origin, args = get_origin(kind), get_args(kind)
    if is_dataclass(kind):
        made: Any = kind
        hints = get_type_hints(kind).items()
        return made(**{name: planted(each, text, number) for name, each in hints})
    if origin in (Union, UnionType):
        return planted(args[0], text, number)
    if origin is Literal:
        return args[0]
    if origin is tuple:
        return (planted(args[0], text, number),) * 2
    if origin is Mapping:
        return {text: text}
    return {bool: True, int: number, float: number + 0.5}.get(kind, text)


def playing(track: Track | None, error: Message | None = None) -> Outline:
    return Outline.of(State().put(PlaybackState(track=track, error=error)), None)


def test_no_text_and_no_measure_of_any_field_changes_the_outline() -> None:
    outlines = list[Outline]()
    for place, text in enumerate(SECRETS):
        slices = {kind: planted(kind, text, 7 * 5**place) for kind in SLICES}
        deck = slices[PlaybackState]
        track = replace(deck.track, ref=f"shelf:r{place}")
        error = replace(deck.error, key="queue.play_failed")
        slices[PlaybackState] = replace(deck, track=track, error=error)
        outlines.append(Outline.of(State(slices), None))
    first, *others = [
        {k: v for k, v in outline.fields.items() if k not in NUMBERS_THAT_LEAVE}
        for outline in outlines
    ]
    assert [*first.values()].count(2) == 12
    assert False not in first.values()
    assert others == [first] * len(others)


def test_each_name_of_the_table_is_a_field_of_the_state() -> None:
    named = {
        f"{kind.__module__.split('.')[2]}.{name}"
        for kind in SLICES
        for name in get_type_hints(kind)
    }
    assert RULES.keys() - named == set()


def test_the_state_leaves_as_counts_yes_or_no_and_closed_words() -> None:
    parts = (
        AutoplayState(on=False),
        DevicesState(active_mic="Microfone Secreto (USB)"),
        MixState(monitor=False, auto_level=False),
        PlaybackState(
            track=Track("youtube:dQw4w9WgXcQ", "Nome Secreto", similar=True),
            status="loading",
            error=Message("queue.empty", {}, "Nome Secreto"),
        ),
        VoiceState(rate=16000),
    )
    at_rest = {kind: kind() for kind in SLICES}
    outline = Outline.of(State(at_rest | {type(part): part for part in parts}), None)
    assert outline.fields == {
        "autoplay.on": False,
        "autoplay.asking_similar": False,
        "autoplay.refused": 0,
        "autoplay.failed_lookups": 0,
        "devices.active_mic": True,
        "devices.active_headphones": False,
        "devices.inputs": 0,
        "devices.outputs": 0,
        "devices.reader_lost": False,
        "devices.reader_reopens": 0,
        "devices.list_reopens": 0,
        "devices.silent_warned": 0,
        "library.shelf": 0,
        "library.downloads": 0,
        "library.unread": 0,
        "library.analyzing": False,
        "library.youtube_down": False,
        "mix.monitor": False,
        "mix.auto_level": False,
        "mix.ducked": False,
        "pairing.phones": 0,
        "pairing.home_url": False,
        "pairing.online": 0,
        "playback.track": "youtube similar",
        "playback.status": "loading",
        "playback.error": "queue.empty",
        "playback.repeat": False,
        "playback.starting": False,
        "playback.load_sent": False,
        "queue.items": 0,
        "queue.history": 0,
        "queue.shuffle": False,
        "queue.stopped_empty": False,
        "queue.retrying": False,
        "queue.retries": 0,
        "transition.coming": False,
        "transition.stage": "idle",
        "voice.muted": False,
        "voice.monitor": False,
        "voice.effect": "none",
        "voice.pedal": False,
        "voice.rate": 16000,
        "voice.asked": False,
        "window.closing": False,
        "window.chromeless": False,
        "window.maximized": False,
    }
    every = sum(map(len, visible(State(at_rest), Role.PC).values()))
    assert outline.left_out == every - len(outline.fields)


def test_a_voice_effect_the_app_does_not_have_stays_out() -> None:
    ids = ("robo", "voice-changer", "none", "fulano")
    told = [Outline.of(State().put(VoiceState(effect=each)), None) for each in ids]
    assert [each.fields.get("voice.effect") for each in told] == [*ids[:3], None]
    assert told[3].left_out == told[0].left_out + 1


def test_the_track_leaves_as_its_source_and_the_error_as_a_key_of_the_app() -> None:
    link = "youtube:https://example.com/Nome Secreto"
    refs = ("shelf:r1", "youtube:dQw4w9WgXcQ", link, "Nome Secreto:r1")
    told = [playing(Track(ref, "Nome Secreto")).fields for ref in refs]
    assert [each.get("playback.track") for each in told] == [
        "shelf chosen",
        "youtube chosen",
        "link chosen",
        None,
    ]
    keys = ("kernel.timeout", "queue.nome_secreto")
    failed = [playing(None, Message(key, {}, key)).fields for key in keys]
    assert [each.get("playback.error") for each in failed] == ["kernel.timeout", None]
    idle = playing(None).fields
    assert (idle["playback.track"], idle["playback.error"]) == ("none", "none")


def test_the_meter_leaves_as_the_health_of_the_ring_with_no_level() -> None:
    off = replace(meter(1, 2.0), mic=0.6, ring=False, readers=0, lap_max_ms=71.0)
    sound = {"ring": False, "readers": 0, "dry_outs": 0, "lap_max_ms": 71.0}
    assert Outline.of(State(), off).sound == sound
    on = replace(off, ring=True, readers=3, headroom_min_ms=12.5, dry_outs=4)
    read = {"ring": True, "readers": 3, "headroom_min_ms": 12.5, "dry_outs": 4}
    assert Outline.of(State(), on).sound == {**sound, **read}
    assert Outline.of(State(), None).sound == {}
