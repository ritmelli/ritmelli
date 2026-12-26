import json
from collections.abc import Iterator, Mapping
from contextlib import suppress
from dataclasses import fields, is_dataclass
from pathlib import Path
from types import NoneType, UnionType
from typing import Any, Literal, Union, get_args, get_origin, get_type_hints

import pytest

import ritmelli.features
from ritmelli.diagnostics import steps
from ritmelli.diagnostics.box import boxed, railed
from ritmelli.diagnostics.journal import FILE, journal
from ritmelli.diagnostics.journal_test import lines
from ritmelli.kernel import Emit, Role, State
from ritmelli.kernel.command import discover
from ritmelli.kernel.effect import EFFECT_PACKAGES, Executor, executors
from ritmelli.kernel.keeper import Keeper
from ritmelli.reports.allowlist import STEP_FIELDS
from ritmelli.sources.effects import DownloadAudio, Downloaded, DownloadProgressed, Hit

SECRET = "Nome Secreto"
NUMBER = 7177
VIDEO = "dQw4w9WgXcQ"
REGISTRY = discover(ritmelli.features)
EXECUTORS = executors("mock", EFFECT_PACKAGES)


def planted(hint: Any, /) -> Iterator[Any]:
    """A value of each kind the type takes: SECRET for a text, NUMBER for a number."""
    origin, args = get_origin(hint), get_args(hint)
    if origin in (Union, UnionType):
        for each in args:
            yield from planted(each)
    elif origin is Literal:
        yield from args
    elif origin is tuple:
        yield tuple(next(planted(each)) for each in args if each is not ...)
    elif origin is Mapping:
        yield {SECRET: next(planted(args[1]))}
    elif is_dataclass(hint):
        yield from filled(hint)
    elif hint in (int, float):
        yield hint(NUMBER)
    else:
        yield {NoneType: None, bool: True, bytes: SECRET.encode()}.get(hint, SECRET)


def filled(kind: Any, /) -> Iterator[Any]:
    """Enough of kind for each field to hold each of its values at least once."""
    hints = get_type_hints(kind)
    values = {each.name: [*planted(hints[each.name])] for each in fields(kind)}
    for n in range(max(map(len, values.values()), default=1)):
        yield kind(**{name: each[n % len(each)] for name, each in values.items()})


def test_no_step_has_a_text_or_a_number_that_its_command_event_or_effect_held(
    recorded: list[Any],
) -> None:
    def idle(*_given: object) -> None:
        pass

    ran = set[str]()
    wrapped = boxed(REGISTRY)
    for name, kind in wrapped.commands.items():
        if apply := getattr(kind, "apply", None):
            ran.add(name)
            for given in filled(kind):
                with suppress(Exception):
                    apply(given, State())
    for (_, event), react in wrapped.reactions.items():
        ran.add(event.__name__)
        for given in filled(event):
            with suppress(Exception):
                react(State(), given)
    for effect, each in EXECUTORS.items():
        ran.add(effect.__name__)
        for given in filled(effect):
            railed({effect: each._replace(run=idle)})[effect].run(given, print)
    told = [each() for each in recorded if not isinstance(each, dict)]
    for step in told:
        del step["at"], step["up"], step["ms"]
    text = json.dumps(told)
    assert (SECRET in text, str(NUMBER) in text) == (False, False)
    assert {step["name"] for step in told} | steps.QUIET == ran
    held = {
        f"{step['name']}.{each}" for step in told for each in step.get("fields", ())
    }
    left = [each for each in STEP_FIELDS if each not in held]
    assert {each.partition(".")[0] for each in left} <= steps.QUIET


def test_a_download_is_a_count_in_the_step_after_it_there_and_in_the_journal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def downloads(effect: DownloadAudio, emit: Emit, /) -> None:
        for n in range(200):
            emit(DownloadProgressed(effect.job, n / 200))
        hit = Hit(effect.ref, SECRET, 90.0, None, None)
        emit(Downloaded(effect, "one.webm", hit, "2026-01-01T00:00:00+00:00"))

    monkeypatch.setattr(steps, "recent", steps.Recent())
    faked = {DownloadAudio: Executor(DownloadAudio, "sound", downloads)}
    keeper = Keeper(boxed(REGISTRY), railed({**EXECUTORS, **faked}), State())
    with journal(tmp_path, {}):
        keeper.start()
        keeper.submit("save", {"youtube_id": VIDEO}, Role.PC, "").result(1)
        keeper.stop()
    told = [each for each in lines(tmp_path / FILE) if each["kind"] == "step"]
    assert [(each["name"], each.get("counted")) for each in told[:3]] == [
        ("save", None),
        ("DownloadAudio", None),
        ("Downloaded", 200),
    ]
    assert told == steps.recent(99)
    assert VIDEO not in (tmp_path / FILE).read_text("utf-8")
