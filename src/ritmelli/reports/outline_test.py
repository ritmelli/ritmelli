from collections.abc import Mapping
from dataclasses import is_dataclass, replace
from types import UnionType
from typing import Any, Literal, Union, get_args, get_origin, get_type_hints

import ritmelli.features
from ritmelli.audio.mock import meter
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.library.state import Download, LibraryState, Record
from ritmelli.features.mix.state import Duck, MixState
from ritmelli.features.pairing.state import PairingState, Phone
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.features.voice.state import Pedal, VoiceState
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Message, State
from ritmelli.kernel.command import discover
from ritmelli.reports.outline import RULES, Outline
from ritmelli.sources.effects import Similar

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


def planted(kind: Any, text: str = SECRETS[0], number: int = 97) -> Any:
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
    outlines = [
        Outline.of(State({k: planted(k, text, 7 * 5**place) for k in SLICES}), None)
        for place, text in enumerate(SECRETS)
    ]
    first, *others = [
        {k: v for k, v in outline.fields.items() if k not in NUMBERS_THAT_LEAVE}
        for outline in outlines
    ]
    assert first["library.shelf"] == 2
    assert others == [first] * len(others)


def test_each_name_of_the_table_is_a_field_of_the_state() -> None:
    named = {
        f"{kind.__module__.split('.')[2]}.{name}"
        for kind in SLICES
        for name in get_type_hints(kind)
    }
    assert RULES.keys() - named == set()


def test_a_filled_state_leaves_as_counts_yes_or_no_and_closed_words() -> None:
    mic = "Microfone Secreto (USB)"
    parts = (
        AutoplayState(False, ("fulano",) * 16, failed_lookups=(planted(Similar),) * 2),
        DevicesState(
            active_mic=mic,
            inputs=(mic,) * 3,
            outputs=(mic,) * 4,
            reader_reopens=5,
            list_reopens=6,
            silent_warned=(mic,) * 7,
        ),
        LibraryState(
            shelf=(planted(Record),) * 8,
            downloads=(planted(Download),) * 9,
            unread=("Nome Secreto.m4a",) * 10,
            analyzing="r1",
        ),
        MixState(monitor=False, auto_level=False, ducked=Duck(6.0, 400)),
        PairingState(phones=(planted(Phone),) * 11, online=("fulano",) * 12),
        PlaybackState(
            track=Track("youtube:dQw4w9WgXcQ", "Nome Secreto", 213.4, similar=True),
            status="loading",
            error=Message("queue.empty", {}, "Nome Secreto"),
        ),
        QueueState(
            items=(planted(Entry),) * 13,
            history=(planted(Track),) * 14,
            retrying="q1",
            retries=15,
        ),
        TransitionState(stage="planning"),
        VoiceState(effect="robo", pedal=Pedal(("fulano",)), rate=16000),
        WindowState(welcome_seen=True),
    )
    at_rest = {kind: kind() for kind in SLICES}
    outline = Outline.of(State(at_rest | {type(part): part for part in parts}), None)
    assert outline.fields == {
        "autoplay.on": False,
        "autoplay.asking_similar": False,
        "autoplay.refused": 16,
        "autoplay.failed_lookups": 2,
        "devices.active_mic": True,
        "devices.active_headphones": False,
        "devices.inputs": 3,
        "devices.outputs": 4,
        "devices.reader_lost": False,
        "devices.reader_reopens": 5,
        "devices.list_reopens": 6,
        "devices.silent_warned": 7,
        "library.shelf": 8,
        "library.downloads": 9,
        "library.unread": 10,
        "library.analyzing": True,
        "library.youtube_down": False,
        "mix.monitor": False,
        "mix.auto_level": False,
        "mix.ducked": True,
        "pairing.phones": 11,
        "pairing.home_url": False,
        "pairing.online": 12,
        "playback.track": "youtube similar",
        "playback.status": "loading",
        "playback.error": "queue.empty",
        "playback.repeat": False,
        "playback.starting": False,
        "playback.load_sent": False,
        "queue.items": 13,
        "queue.history": 14,
        "queue.shuffle": False,
        "queue.stopped_empty": False,
        "queue.retrying": True,
        "queue.retries": 15,
        "transition.coming": False,
        "transition.stage": "planning",
        "voice.muted": False,
        "voice.monitor": False,
        "voice.effect": "robo",
        "voice.pedal": True,
        "voice.rate": 16000,
        "voice.asked": False,
        "window.closing": False,
        "window.chromeless": False,
        "window.maximized": False,
    }
    every = sum(len(get_type_hints(kind)) for kind in SLICES)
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
    keys = ("kernel.timeout", "Nome Secreto")
    failed = [playing(None, Message(key, {}, key)).fields for key in keys]
    assert [each.get("playback.error") for each in failed] == ["kernel.timeout", None]
    idle = playing(None).fields
    assert (idle["playback.track"], idle["playback.error"]) == ("none", "none")


def test_the_meter_leaves_as_the_health_of_the_ring_with_no_level() -> None:
    before = replace(meter(1, 2.0), mic=0.6, readers=3, dry_outs=4, lap_max_ms=71.0)
    sound = {"ring": True, "readers": 3, "dry_outs": 4, "lap_max_ms": 71.0}
    assert Outline.of(State(), before).sound == sound
    read = Outline.of(State(), replace(before, headroom_min_ms=12.5))
    assert read.sound == {**sound, "headroom_min_ms": 12.5}
    assert Outline.of(State(), None).sound == {}
