import asyncio
import json
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future
from contextlib import suppress
from pathlib import Path
from queue import SimpleQueue
from typing import Any

import pytest
from aiohttp import web

from ritmelli.diagnostics import steps
from ritmelli.diagnostics.calls import Record
from ritmelli.diagnostics.trace_test import SECRETS
from ritmelli.kernel import Emit, Role, message
from ritmelli.kernel.command import Registry
from ritmelli.kernel.contract import contract
from ritmelli.kernel.keeper import Reply
from ritmelli.kernel.keeper_test import Boom, PlayQueued, Resolve, Set, kept, started
from ritmelli.kernel.lane_test import Load
from ritmelli.kernel.reply_test import Slow
from ritmelli.testing_test import NEEDS, VOLUME, volume
from ritmelli.transports.http_local import REQUEST_ID
from ritmelli.transports.http_local_test import Client, pc, said, served

SECRET = SECRETS[0]
SLOW = Registry({"slow": Slow}, (), {})


def by_header(asked: web.Request, /) -> Role:
    return Role(asked.headers.get("As", "pc"))


def test_only_a_refusal_that_no_apply_gave_is_a_step_of_its_own_and_none_has_a_text(
    request: pytest.FixtureRequest,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    recorded: list[Record | Callable[[], Record]],
) -> None:
    def runs(effect: Resolve, _emit: Emit, /) -> None:
        if effect.ref == "older":
            keeper.submit("load", {"ref": "fails"}, Role.PC, "")
        elif effect.ref == "fails":
            raise LookupError

    mix = volume(tmp_path, monkeypatch, "planted_refused", VOLUME.replace("KEY", NEEDS))
    named = {
        "boom": Boom,
        "load": Load,
        "play_queued": PlayQueued,
        "set": Set,
        "slow": Slow,
        "volume": mix.Volume,
    }
    registry = Registry(named, (), {})
    keeper = started(request, kept(registry, "sound", runs))
    own, twice = {"As": "phone"}, {"As": "remote", REQUEST_ID: "a"}
    asked: list[tuple[str, dict[str, Any], dict[str, str], str | None]] = [
        (SECRET, {}, own, "kernel.unknown_command"),
        ("set", {"n": 1}, twice, "kernel.not_allowed"),
        (SECRET, {}, twice, "kernel.not_allowed"),
        ("play_queued", {"qid": SECRET}, {}, "kernel.not_implemented"),
        ("set", {SECRET: SECRET}, {}, "kernel.bad_argument"),
        ("load", {"ref": "older"}, {}, "kernel.superseded"),
        ("slow", {}, {}, "kernel.timeout"),
        ("set", {"n": 1}, {}, None),
        ("volume", {}, {}, "volume.needs_level_or_step"),
        ("boom", {}, {}, "kernel.defect"),
        ("load", {"ref": "fails"}, {}, "kernel.effect_failed"),
    ]
    took = dict[str, float]()

    async def talk(client: Client) -> list[str | None]:
        keys = list[str | None]()
        for name, args, headers, _ in asked:
            path = f"/api/command/{name}"
            began = time.perf_counter()
            _, text = await said(client, "POST", path, json=args, headers=headers)
            took[name] = time.perf_counter() - began
            keys.append(json.loads(text).get("error", {}).get("key"))
        return keys

    monkeypatch.setattr(steps, "recent", steps.Recent())
    keys = served((keeper, contract(registry)), by_header, talk)
    assert keys == [key for *_, key in asked]
    told: list[Record] = [
        each if isinstance(each, dict) else each() for each in recorded
    ]
    waited = told[-1]["numbers"]["waited_seconds"]
    assert Slow.TIMEOUT / 2 < waited < took["slow"]
    assert told[-2]["ms"] == round(waited * 1000, 1)
    for each in told:
        for measured in ("at", "up", "ms", "numbers"):
            each.pop(measured, None)
    step = {"kind": "step", "opens": False}
    late = {"kind": "reason", "opens": False, "process": "app"}
    assert told == [
        step | {"name": "?", "role": "phone", "result": "kernel.unknown_command"},
        step | {"name": "set", "role": "remote", "result": "kernel.not_allowed"},
        step | {"name": "?", "role": "remote", "result": "kernel.not_allowed"},
        step
        | {"name": "play_queued", "role": "pc", "result": "kernel.not_implemented"},
        step | {"name": "set", "role": "pc", "result": "kernel.bad_argument"},
        step | {"name": "load", "role": "pc", "result": "kernel.superseded"},
        step | {"name": "slow", "role": "pc", "result": "kernel.timeout"},
        late | {"code": "command.timed_out"},
    ]


def test_a_caller_that_leaves_before_the_deadline_leaves_no_step_and_no_reason(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch, recorded: list[Any]
) -> None:
    sent, gone = SimpleQueue[str](), threading.Event()
    replies = list[Future[Reply]]()

    def holds(effect: Resolve, _emit: Emit, /) -> None:
        sent.put(effect.ref)
        gone.wait(1)

    keeper = started(request, kept(SLOW, "sound", holds))
    submit = keeper.submit

    def submitted(*given: Any) -> Future[Reply]:
        replies.append(submit(*given))
        return replies[-1]

    async def talk(client: Client) -> Reply:
        asked = asyncio.create_task(said(client, "POST", "/api/command/slow"))
        await asyncio.to_thread(sent.get, timeout=1)
        asked.cancel()
        with suppress(asyncio.CancelledError):
            await asked
        await said(client, "GET", "/api/contract")
        gone.set()
        late = await asyncio.to_thread(replies[0].result, 1)
        await said(client, "GET", "/api/contract")
        return late

    monkeypatch.setattr(keeper, "submit", submitted)
    late = served((keeper, contract(SLOW)), pc, talk)
    assert late.error == message("ritmelli.kernel", "kernel.timeout")
    assert recorded == []
