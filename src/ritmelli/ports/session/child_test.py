import asyncio
import gc
import ssl
from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import BaseTestServer

from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import Role, State
from ritmelli.kernel.command import Registry
from ritmelli.kernel.contract import contract
from ritmelli.kernel.keeper import Keeper
from ritmelli.kernel.keeper_test import Count, started
from ritmelli.kernel.remote_test import Bump
from ritmelli.ports.session import local_app, pace, relink
from ritmelli.ports.session.child import Asked, Child
from ritmelli.ports.session.cut import QUEUE_ITEMS
from ritmelli.ports.session.local_app_test import TOKEN, by_token, planted
from ritmelli.ports.session.outbound import Outbound
from ritmelli.ports.session.relay_test import (
    CAPS,
    FROM_PC,
    FROM_SERVER,
    HELLO,
    LATER,
    LIMITS,
    Relay,
)
from ritmelli.ports.session.relink_test import Time
from ritmelli.ports.session.states import STATES_PER_SECOND
from ritmelli.transports.http_local import RoleOf
from ritmelli.transports.http_local_test import Client, Planted, served

TLS = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
SKIP: dict[str, Any] = FROM_SERVER["a command with no arguments"]
STOP = SKIP | {"id": "a5", "name": "stop"}


async def until(seen: Callable[[], object]) -> None:
    while not seen():
        await asyncio.sleep(0.001)


def asked_of(app: Client | BaseTestServer, relay: Relay) -> Asked:
    port, address = app.make_url("/").port, str(relay.make_url("/").origin())
    assert port is not None
    return Asked(address, HELLO["app"], port, TOKEN, HELLO["invite"])


class Bench:
    """A child in this process, between an app and the fake relay. Its clock jumps over
    each wait."""

    def __init__(self, asked: Asked, relay: Relay) -> None:
        self.relay, self.said = relay, list[str]()
        self.left = asyncio.Queue[str]()
        self.ended = asyncio.create_task(self._run(asked))

    async def _run(self, asked: Asked) -> str | None:
        async with Outbound(TLS).opened() as out:
            made = Child(asked, out, self.said.append, Time().clock)
            return await made.run(self.left)

    async def leave(self, reason: str) -> str | None:
        await self.left.put(reason)
        return await self.ended

    async def ask(self, *messages: dict[str, Any]) -> None:
        for message in messages:
            await self.relay.open[-1][0].send_json(message)

    async def heard(self, count: int) -> list[dict[str, Any]]:
        await until(lambda: len(self.relay.messages) >= count)
        return self.relay.messages


def between(
    request: pytest.FixtureRequest,
    said: Callable[[Bench], Awaitable[None]],
    given: Planted | None = None,
    role_of: RoleOf = by_token,
    made: Callable[[], Relay] = Relay,
) -> None:
    """Fails also when an error of the child reached nobody, or was worth a report."""
    logged, told = map(request.getfixturevalue, ("caplog", "recorded"))

    async def talk(client: Client) -> None:
        async with (relay := made()):
            bench = Bench(asked_of(client, relay), relay)
            try:
                await said(bench)
            finally:
                bench.ended.cancel()

    served(given or planted(request), role_of, talk)
    gc.collect()
    assert (logged.records, told) == ([], [])


def test_the_relay_is_shown_the_app_and_asks_it_until_the_person_ends_the_session(
    request: pytest.FixtureRequest,
) -> None:
    async def said(bench: Bench) -> None:
        messages = await bench.heard(3)
        state: dict[str, Any] = {"type": "state", "rev": 0}
        state["state"] = {"keeper_test": {}}
        caps = CAPS | {"commands": ["skip"], "run": messages[1]["run"]}
        assert messages == [HELLO, caps, state]
        await bench.ask(LATER | {"reason": "later"}, STOP)
        await bench.heard(5)
        refusal = FROM_PC["a name out of the caps"] | {"rev": 0}
        assert messages[3:] == [refusal, state]
        await bench.ask(SKIP)
        await bench.heard(7)
        reply = FROM_PC["a reply with no data"] | {"rev": 1, "data": {"n": 1}}
        assert messages[5:] == [reply, state | {"rev": 1}]
        await bench.ask(*(SKIP | {"id": f"b{n}"} for n in range(5)))
        many = FROM_PC["too many commands"]["error"]
        await until(lambda: [each for each in messages if each.get("error") == many])
        assert await bench.leave("host_ended") == "host_ended"
        assert bench.said == ["linked"]
        assert messages[-1] == FROM_PC["the person pressed stop"]

    between(request, said)


def test_an_app_that_is_back_gives_its_caps_and_its_cut_snapshot_on_the_same_link(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    songs = tuple(Entry(f"q{n}", f"mock:{n}", "x" * 1100) for n in range(1001))
    registry = Registry({"skip": Bump}, (Count, PlaybackState, QueueState), {})
    state = State().put(Count()).put(PlaybackState()).put(QueueState(items=songs))
    given = started(request, Keeper(registry, {}, state)), contract(registry)
    asked: list[web.Request] = []

    def role_of(sent: web.Request, /) -> Role:
        asked.append(sent)
        return by_token(sent)

    async def said(bench: Bench) -> None:
        await bench.heard(3)
        socket, _ = bench.relay.open[-1]
        given[1]["commands"].clear()
        assert asked[0].transport is not None
        asked[0].transport.close()
        _, caps, shown, *again = await bench.heard(5)
        assert again == [caps | {"commands": []}, shown]
        titles = [each["title"] for each in shown["state"]["queue"]["items"]]
        assert titles == ["x" * 1000] * len(titles) and 500 < len(titles) < 1000
        await bench.ask(SKIP)
        _, *_, reply, _ = await bench.heard(7)
        assert reply["error"]["key"] == "session.not_offered"
        await bench.ask(FROM_SERVER["the call ended"])
        assert (await bench.ended, bench.said) == ("call_ended", ["linked"])
        await until(lambda: socket.closed)
        assert (socket.close_code, len(bench.relay.messages)) == (1000, 7)

    monkeypatch.setattr(local_app, "sleep", Time().sleep)
    between(request, said, given, role_of)


def test_the_numbers_of_the_child_are_those_both_sides_share() -> None:
    waits = relink.Waits(Time().clock)
    ours = {
        "resume_within_s": relink.LOST_S,
        "retry_waits_s": [waits.after_drop() for _ in LIMITS["retry_waits_s"]],
        "retry_reset_s": relink.STEADY_S,
        "queue_items": QUEUE_ITEMS,
        "states_per_second": STATES_PER_SECOND,
        "commands_per_second": pace.COMMANDS_PER_SECOND,
        "command_burst": pace.COMMAND_BURST,
        "requests_per_minute": pace.REQUESTS_PER_MINUTE,
        "request_burst": pace.REQUEST_BURST,
        "song_changes_per_minute": pace.SONG_CHANGES_PER_MINUTE,
        "song_change_burst": pace.SONG_CHANGE_BURST,
    }
    assert ours == {name: LIMITS[name] for name in ours}
