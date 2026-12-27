import asyncio
import json
import threading
import time
from collections.abc import AsyncIterator, Callable
from concurrent.futures import Future
from contextlib import suppress
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web

from ritmelli.diagnostics import steps
from ritmelli.diagnostics.calls import Record
from ritmelli.diagnostics.trace_test import SECRETS
from ritmelli.kernel import Emit, Role, State, message
from ritmelli.kernel.command import Registry
from ritmelli.kernel.contract import contract
from ritmelli.kernel.effect import Executor
from ritmelli.kernel.keeper import Keeper, Reply
from ritmelli.kernel.keeper_test import Boom, PlayQueued, Resolve, Set, kept, started
from ritmelli.kernel.lane_test import Load
from ritmelli.kernel.reply import KEPT
from ritmelli.kernel.reply_test import Slow
from ritmelli.testing_test import NEEDS, VOLUME, volume
from ritmelli.transports.http_local import REQUEST_ID
from ritmelli.transports.http_local_test import Client, Planted, pc, said, served

SECRET = SECRETS[0]
SLOW = Registry({"set": Set, "slow": Slow}, (), {})
REMOTE = {"As": "remote", REQUEST_ID: "a"}
ASKED: list[tuple[str, dict[str, Any], dict[str, str], str | None]] = [
    (SECRET, {}, {"As": "phone"}, "kernel.unknown_command"),
    (f"set {SECRET} set", {}, {"As": "public"}, "kernel.unknown_command"),
    ("set", {"n": 1}, REMOTE, "kernel.not_allowed"),
    (SECRET, {}, REMOTE, "kernel.not_allowed"),
    ("play_queued", {"qid": SECRET}, {}, "kernel.not_implemented"),
    ("set", {SECRET: SECRET}, {}, "kernel.bad_argument"),
    ("set", {SECRET: SECRET}, {REQUEST_ID: "a"}, "kernel.bad_argument"),
    ("load", {"ref": "older"}, {}, "kernel.superseded"),
    ("slow", {}, {}, "kernel.timeout"),
    ("set", {"n": 1}, {}, None),
    ("volume", {}, {}, "volume.needs_level_or_step"),
    ("boom", {}, {}, "kernel.defect"),
    ("load", {"ref": "fails"}, {}, "kernel.effect_failed"),
]


def by_header(asked: web.Request, /) -> Role:
    return Role(asked.headers.get("As", "pc"))


def seen(recorded: list[Any], /) -> list[Record]:
    told: list[Any] = [each() if callable(each) else each for each in recorded]
    return [{k: v for k, v in each.items() if k not in ("at", "up")} for each in told]


def step(name: str, role: str, key: str, /) -> Record:
    ended = {"name": name, "role": role, "result": f"kernel.{key}"}
    return {"kind": "step", "opens": False, **ended}


def late(waited: float, /) -> Record:
    told = {"kind": "reason", "opens": False, "process": "app"}
    return {**told, "code": "command.timed_out", "numbers": {"waited_seconds": waited}}


def refusing(
    request: pytest.FixtureRequest,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    waits: Callable[[], None] = lambda: None,
    /,
) -> Planted:
    """`waits` runs while the older load and the slow command wait for their effect."""

    def runs(effect: Resolve, _emit: Emit, /) -> None:
        if effect.ref in ("older", "late"):
            waits()
        if effect.ref == "older":
            keeper.submit("load", {"ref": "fails"}, Role.PC, "")
        elif effect.ref == "fails":
            raise LookupError

    mix = volume(tmp_path, monkeypatch, "planted_refused", VOLUME.replace("KEY", NEEDS))
    rest = {"boom": Boom, "load": Load, "play_queued": PlayQueued, "volume": mix.Volume}
    registry = Registry({**SLOW.commands, **rest}, (), {})
    keeper = started(request, kept(registry, "sound", runs))
    return keeper, contract(registry)


def test_only_a_refusal_that_no_apply_gave_is_a_step_of_its_own_and_none_has_a_text(
    request: pytest.FixtureRequest,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    recorded: list[Any],
) -> None:
    async def talk(client: Client) -> list[str | None]:
        keys = list[str | None]()
        for name, args, headers, _ in ASKED:
            path = f"/api/command/{name}"
            _, text = await said(client, "POST", path, json=args, headers=headers)
            keys.append(json.loads(text).get("error", {}).get("key"))
        return keys

    monkeypatch.setattr(steps, "recent", steps.Recent())
    given = refusing(request, tmp_path, monkeypatch)
    began = time.perf_counter()
    keys = served(given, by_header, talk)
    took = time.perf_counter() - began
    assert keys == [key for *_, key in ASKED]
    assert steps.recent(99) == [each() for each in recorded if callable(each)]
    told = seen(recorded)
    waited = told[-1]["numbers"]["waited_seconds"]
    assert Slow.TIMEOUT / 2 < waited < took
    assert told[-2]["ms"] == round(waited * 1000, 1)
    for each in told:
        each.pop("ms", None)
    assert told == [
        step("?", "phone", "unknown_command"),
        step("?", "public", "unknown_command"),
        step("set", "remote", "not_allowed"),
        step("play_queued", "pc", "not_implemented"),
        step("set", "pc", "bad_argument"),
        step("set", "pc", "bad_argument"),
        step("load", "pc", "superseded"),
        step("slow", "pc", "timeout"),
        late(waited),
    ]


def test_the_wait_of_each_refusal_starts_before_the_body_of_the_request_comes(
    request: pytest.FixtureRequest,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    recorded: list[Any],
) -> None:
    now, entered = [100.0], asyncio.Semaphore(0)

    def passes(seconds: float = 10.0, /) -> None:
        now[0] += seconds

    def role_of(asked: web.Request, /) -> Role:
        entered.release()
        return by_header(asked)

    async def slowly(args: dict[str, Any], seconds: float, /) -> AsyncIterator[bytes]:
        yield b" "
        await entered.acquire()
        passes(seconds)
        yield json.dumps(args).encode()

    async def talk(client: Client) -> None:
        for seconds, (name, args, headers, _) in enumerate(ASKED, 1):
            body, path = slowly(args, seconds), f"/api/command/{name}"
            await said(client, "POST", path, data=body, headers=headers)

    monkeypatch.setattr(time, "perf_counter", lambda: now[0])
    served(refusing(request, tmp_path, monkeypatch, passes), role_of, talk)
    *told, last = seen(recorded)
    waited = [1000.0, 2000.0, 3000.0, 5000.0, 6000.0, 7000.0, 18000.0, 19000.0]
    assert [each["ms"] for each in told] == waited
    assert last == late(19.0)


class Held(Keeper):
    """Holds the slow command from `sent` to `gone`, and keeps the replies it gives."""

    def __init__(self) -> None:
        self.sent, self.gone = threading.Event(), threading.Event()
        self.replies = list[Future[Reply]]()
        super().__init__(
            SLOW, {Resolve: Executor(Resolve, "sound", self.holds)}, State()
        )

    def holds(self, _effect: Resolve, _emit: Emit, /) -> None:
        self.sent.set()
        self.gone.wait(1)

    def submit(self, *given: Any) -> Future[Reply]:
        self.replies.append(super().submit(*given))
        return self.replies[-1]

    async def leaves(self, client: Client, asked: asyncio.Task[Any], /) -> None:
        asked.cancel()
        with suppress(asyncio.CancelledError):
            await asked
        await said(client, "GET", "/api/contract")


def test_a_caller_that_leaves_before_the_deadline_leaves_no_step_and_no_reason(
    request: pytest.FixtureRequest, recorded: list[Any]
) -> None:
    held = Held()

    async def talk(client: Client) -> Reply:
        asked = asyncio.create_task(said(client, "POST", "/api/command/slow"))
        assert await asyncio.to_thread(held.sent.wait, 1)
        await held.leaves(client, asked)
        held.gone.set()
        ended = await asyncio.to_thread(held.replies[0].result, 1)
        await said(client, "GET", "/api/contract")
        return ended

    ended = served((started(request, held), contract(SLOW)), pc, talk)
    assert ended.error == message("ritmelli.kernel", "kernel.timeout")
    assert recorded == []


def test_a_late_command_sent_again_is_told_once_with_its_own_name_and_its_own_wait(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch, recorded: list[Any]
) -> None:
    now, held = [100.0], Held()

    async def talk(client: Client) -> set[str]:
        def ask(name: str, /) -> asyncio.Task[tuple[int, str]]:
            path, headers = f"/api/command/{name}", REMOTE | {REQUEST_ID: str(seconds)}
            return asyncio.create_task(said(client, "POST", path, headers=headers))

        asked = list[asyncio.Task[tuple[int, str]]]()
        for falls, early, seconds in (0, 1, 10), (1, 1, 20), (1, 0, 30):
            asked.append(ask("slow"))
            assert await asyncio.to_thread(held.sent.wait, 1)
            first = held.replies[-1]
            ended = asyncio.wrap_future(first)
            if falls:
                await held.leaves(client, asked.pop())
            if early:
                asked.append(ask("set"))
                while held.replies[-1] is first:
                    await asyncio.sleep(0)
            now[0] += seconds
            held.sent.clear()
            held.gone.set()
            await ended
            held.gone.clear()
            now[0] += 60
            asked += [ask(name) for name in ("set", "slow")[: early + 1]]
            await asyncio.wait(asked)
        return {json.loads((await each)[1])["error"]["key"] for each in asked}

    monkeypatch.setattr(Slow, "ROLES", frozenset({Role.REMOTE}))
    monkeypatch.setattr(time, "perf_counter", lambda: now[0])
    keys = served((started(request, held), contract(SLOW)), by_header, talk)
    assert keys == {"kernel.timeout"}
    slow = step("slow", "remote", "timeout")
    assert seen(recorded) == [
        told
        for wait in (10.0, 20.0, 30.0)
        for told in (slow | {"ms": wait * 1000}, late(wait))
    ]


def test_a_request_with_an_id_the_keeper_no_longer_keeps_or_with_none_is_a_new_one(
    request: pytest.FixtureRequest, recorded: list[Any]
) -> None:
    names = [SECRET, "Set", " set", "set ", "se"] * int(KEPT)
    others = [(names[n], f"one id {n} of many") for n in range(1, int(KEPT))]
    asked = [(SECRET, "a"), *others, ("set", "a"), (SECRET, "A"), ("set", "a")]

    async def talk(client: Client) -> None:
        for name, sent in asked:
            headers = REMOTE | {REQUEST_ID: sent}
            await said(client, "POST", f"/api/command/{name}", headers=headers)
        for _ in range(2):
            await said(client, "POST", "/api/command/set", headers={"As": "remote"})
        await said(client, "POST", f"/api/command/{SECRET}")

    keeper = started(request, kept(SLOW, "sound", lambda _, __: None))
    served((keeper, contract(SLOW)), by_header, talk)
    told = [(each["name"], each["result"]) for each in seen(recorded)]
    unknown, refused = ("?", "kernel.unknown_command"), ("set", "kernel.not_allowed")
    assert told == [unknown] * (int(KEPT) + 1) + [refused] * 3 + [unknown]
