import json
from collections.abc import Iterator
from contextlib import suppress
from dataclasses import fields
from pathlib import Path
from types import NoneType, UnionType
from typing import Any, Literal, Union, get_args, get_origin, get_type_hints

import pytest

import ritmelli.features
from ritmelli.diagnostics import steps
from ritmelli.diagnostics.box import boxed, railed
from ritmelli.diagnostics.calls import Record
from ritmelli.diagnostics.journal import FILE, journal
from ritmelli.diagnostics.journal_test import lines
from ritmelli.kernel import Emit, Role, State
from ritmelli.kernel.command import discover
from ritmelli.kernel.effect import EFFECT_PACKAGES, Executor, executors
from ritmelli.kernel.keeper import Keeper
from ritmelli.reports.allowlist import STEP_FIELDS
from ritmelli.reports.outline_test import planted
from ritmelli.sources.effects import DownloadAudio, Downloaded, DownloadProgressed, Hit
from ritmelli.storage.effects import SaveShelf

SECRET = "Nome Secreto"
NUMBER = 7177
VIDEO = "dQw4w9WgXcQ"
REGISTRY = discover(ritmelli.features)
EXECUTORS = executors("mock", EFFECT_PACKAGES)


def taken(hint: Any, /) -> list[Any]:
    """The types a field of type hint takes, but for None, which holds nothing."""
    types = get_args(hint) if get_origin(hint) in (Union, UnionType) else (hint,)
    return [each for each in types if each is not NoneType]


def filled(kind: Any, /) -> Iterator[Any]:
    """kind once for each type of the field that takes the most, so each type of each
    field has its turn, with SECRET in each text and NUMBER in each number."""
    hints = get_type_hints(kind)
    types = {each.name: taken(hints[each.name]) for each in fields(kind)}
    for turn in range(max(map(len, types.values()), default=1)):
        held = {name: each[turn % len(each)] for name, each in types.items()}
        yield kind(**{name: planted(held[name], SECRET, NUMBER) for name in held})


def hinted(kind: Any, name: str, /) -> Any:
    """The type of the field of kind with that name, or of what its property returns."""
    made = getattr(kind, name, None)
    if isinstance(made, property):
        return get_type_hints(made.fget)["return"]
    return get_type_hints(kind)[name]


def opened(hint: Any, /) -> set[Any]:
    """What a type lets in, also inside a union, that is not only yes, no or a word of
    the source. Any other type counts as open, such as a tuple, which has a length."""
    origin = get_origin(hint)
    if origin in (Union, UnionType):
        return set[Any]().union(*map(opened, get_args(hint)))
    known = origin is Literal or hint in (bool, NoneType)
    return set() if known else {hint}


def idle(*_given: object) -> None:
    pass


def fails(*_given: object) -> None:
    raise LookupError(SECRET, NUMBER)


def test_no_step_has_a_text_or_a_number_that_its_command_event_or_effect_held(
    recorded: list[Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    counted = {*steps.QUIET, "Waited"}
    monkeypatch.setattr(steps, "QUIET", frozenset[str]())
    monkeypatch.setattr(steps, "_filled", dict[str, Any])
    ran = dict[tuple[str, str | None], Any]()
    wrapped = boxed(REGISTRY)
    for name, kind in wrapped.commands.items():
        if apply := getattr(kind, "apply", None):
            ran[name, None] = kind
            for given in filled(kind):
                apply(given, State())
    for (feature, event), react in wrapped.reactions.items():
        ran[event.__name__, feature] = event
        for given in filled(event):
            with suppress(Exception):
                react(State(), given)
    for effect, each in EXECUTORS.items():
        ran[effect.__name__, None] = effect
        for work in (idle, fails):
            run = railed({effect: each._replace(run=work)})[effect].run
            for given in filled(effect):
                with suppress(LookupError):
                    run(given, print)
    records: list[Record] = [e if isinstance(e, dict) else e() for e in recorded]
    for each in records:
        del each["at"], each["up"]
        each.pop("ms", None)
    text = json.dumps(records)
    assert (SECRET in text, str(NUMBER) in text) == (False, False)
    told = [each for each in records if each["kind"] == "step"]
    assert {(step["name"], step.get("of")) for step in told} == ran.keys()
    assert counted - {name for name, _ in ran} == set()
    held = {
        f"{step['name']}.{each}": hinted(ran[step["name"], step.get("of")], each)
        for step in told
        for each in step["fields"] or ()
    }
    assert {each: hint for each, hint in held.items() if opened(hint)} == {}
    named = (*STEP_FIELDS, "DeckAsked.repeat", "VoicePresetTaken.by_app")
    assert [each for each in named if each not in held] == []


def test_a_download_is_a_count_in_the_step_after_it_there_and_in_the_journal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def downloads(effect: DownloadAudio, emit: Emit, /) -> None:
        for n in range(200):
            emit(DownloadProgressed(effect.job, n / 200))
        hit = Hit(effect.ref, SECRET, 90.0, None, None)
        emit(Downloaded(effect, "one.webm", hit, "2026-01-01T00:00:00+00:00"))

    monkeypatch.setattr(steps, "recent", steps.Recent())
    faked = {
        SaveShelf: Executor(SaveShelf, "sound", idle),
        DownloadAudio: Executor(DownloadAudio, "sound", downloads),
    }
    keeper = Keeper(boxed(REGISTRY), railed({**EXECUTORS, **faked}), State())
    with journal(tmp_path, {}):
        keeper.start()
        keeper.submit("save", {"youtube_id": VIDEO}, Role.PC, "").result(1)
        keeper.stop()
    told = [each for each in lines(tmp_path / FILE) if each["kind"] == "step"]
    assert [(each["name"], each.get("counted")) for each in told[:4]] == [
        ("save", None),
        ("SaveShelf", None),
        ("DownloadAudio", None),
        ("Downloaded", 200),
    ]
    assert told == steps.recent(99)
