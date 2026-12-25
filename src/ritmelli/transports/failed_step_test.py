import io
import json
import sys
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any, NoReturn

import pytest

from ritmelli.features.mix.volume import Volume
from ritmelli.kernel.effect import Effect, Executor
from ritmelli.sources import children
from ritmelli.sources.effects import SearchTracks
from ritmelli.storage.legacy import folder
from ritmelli.transports import mock, run
from ritmelli.transports.mock_test import asked
from ritmelli.transports.run_test import cold, quiet

type Made = dict[type[Effect], Executor]


def broken(*_given: object) -> NoReturn:
    raise LookupError


def breaking(real: Callable[..., Made], /) -> Callable[..., Made]:
    def made(*given: Any) -> Made:
        found = real(*given)
        return {**found, SearchTracks: found[SearchTracks]._replace(run=broken)}

    return made


def failed(address: str, /) -> list[str]:
    sent = {"volume": '{"level": 0.3}', "search": '{"text": "one"}'}
    said = [
        asked(address, "POST", f"/api/command/{name}", body=body)
        for name, body in sent.items()
    ]
    return [json.loads(each.read())["error"]["key"] for each in said]


KEYS = ["kernel.defect", "kernel.effect_failed"]
PLACES = ["volume", "SearchTracks"]


def test_the_mock_records_a_command_and_an_effect_that_fail(
    monkeypatch: pytest.MonkeyPatch, recorded: list[dict[str, Any]]
) -> None:
    pipe = io.BytesIO()
    keys: list[str] = []

    def talk() -> str:
        keys.extend(failed(json.loads(pipe.getvalue())["pc"].removeprefix("http://")))
        return ""

    monkeypatch.setattr(Volume, "apply", broken)
    monkeypatch.setattr(mock, "executors", breaking(mock.executors))
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(pipe, "utf-8"))
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(read=talk))
    assert mock.main([]) == 0
    assert (keys, [told["where"] for told in recorded]) == (KEYS, PLACES)


def test_the_run_mode_records_a_command_and_an_effect_that_fail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recorded: list[dict[str, Any]]
) -> None:
    monkeypatch.setattr(Volume, "apply", broken)
    monkeypatch.setattr(run, "mixed_executors", breaking(run.mixed_executors))
    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    monkeypatch.setattr(children, "warm", cold)
    quiet(monkeypatch, [])
    running = run.served(0)
    try:
        keys = failed(f"127.0.0.1:{running.port}")
    finally:
        running.close()
    assert (keys, [told["where"] for told in recorded]) == (KEYS, PLACES)
