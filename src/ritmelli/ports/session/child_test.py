import asyncio
import gc
from collections.abc import Awaitable, Callable
from typing import Any, cast
from unittest.mock import AsyncMock

import pytest
from aiohttp import web

from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State
from ritmelli.kernel.command import Registry
from ritmelli.kernel.contract import contract
from ritmelli.kernel.keeper import Keeper
from ritmelli.kernel.keeper_test import started
from ritmelli.kernel.remote_test import Bump
from ritmelli.ports.session.child import Asked, Child
from ritmelli.ports.session.cut_test import queued
from ritmelli.ports.session.link import Link
from ritmelli.ports.session.local_app import LocalApp
from ritmelli.ports.session.local_app_test import TOKEN, by_token, planted
from ritmelli.ports.session.outbound import Outbound
from ritmelli.ports.session.outbound_test import TLS
from ritmelli.ports.session.relay_test import CAPS, FROM_PC, FROM_SERVER, HELLO, Relay
from ritmelli.ports.session.relink_test import Time
from ritmelli.transports.http_local_test import Client, Planted, served

SKIP: dict[str, Any] = FROM_SERVER["a command with no arguments"]
STOP = SKIP | {"id": "a5", "name": "stop"}
type Said = Callable[[Bench], Awaitable[None]]


async def until(done: Callable[[], object], turns: int = 10**5) -> None:
    while not done() and (turns := turns - 1):
        await asyncio.sleep(0)


class Bench:
    def __init__(self, port: Any, relay: Relay, sent: list[web.Request]) -> None:
        self.port, self.relay, self.sent = port, relay, sent
        self.said, self.left = list[str](), asyncio.Queue[str]()
        url = str(relay.make_url("/").origin())
        asked = Asked(url, HELLO["app"], port, TOKEN, HELLO["invite"])
        self.ended = asyncio.create_task(self._run(asked))

    async def _run(self, what: Asked) -> str | None:
        async with Outbound(TLS).opened() as out:
            return await Child(what, out, self.said.append, Time().clock).run(self.left)

    async def ask(self, *messages: dict[str, Any]) -> None:
        for message in messages:
            await self.relay.open[-1][0].send_json(message)

    async def heard(self, count: int) -> list[dict[str, Any]]:
        await until(lambda: len(self.relay.messages) >= count)
        return self.relay.messages


def between(request: Any, said: Said, given: Planted | None = None) -> None:
    """Fails also when an error of the child reached nobody, or was worth a report."""
    logged, told = map(request.getfixturevalue, ("caplog", "recorded"))
    sent: list[web.Request] = []

    async def talk(client: Client) -> None:
        async with (relay := Relay()):
            bench = Bench(client.port, relay, sent)
            try:
                await said(bench)
            finally:
                bench.ended.cancel()

    served(given or planted(request), lambda r: sent.append(r) or by_token(r), talk)
    gc.collect()
    assert (logged.records, told) == ([], [])


def test_the_relay_is_shown_the_app_and_asks_it_until_the_person_ends_the_session(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    posts, ends, goodbye = LocalApp.post, Link.end, asyncio.Event()

    async def end(link: Link, reason: str) -> None:
        goodbye.set()
        await until(lambda: False, 1000)
        await ends(link, reason)

    async def said(bench: Bench) -> None:
        async def post(app: LocalApp, *ask: Any) -> object:
            if ask[2] != "a2":
                await (goodbye.wait() if ask[2] == "b3" else bench.heard(7))
            return await posts(app, *ask) | ({"rev": 4} if ask[2] == "a2" else {})

        monkeypatch.setattr(LocalApp, "post", post)
        messages = await bench.heard(3)
        state = FROM_PC["nothing playing"] | {"state": {"keeper_test": {}}}
        caps = CAPS | {"commands": ["skip"], "run": messages[1]["run"]}
        assert messages == [HELLO, caps, state]
        await bench.ask(FROM_SERVER["the microphone is open in the call"])
        await bench.ask(SKIP | {"type": "later", "id": "a8"}, STOP)
        refusal = FROM_PC["a name out of the caps"] | {"rev": 0}
        assert (await bench.heard(5))[3:] == [refusal, state]
        await bench.ask(SKIP)
        early = FROM_PC["a reply with no data"] | {"rev": 4, "data": {"n": 1}}
        assert (await bench.heard(6))[5:] == [early]
        await bench.ask(*(SKIP | {"id": f"b{n}"} for n in range(5)))
        await until(lambda: {"b0", "b1", "b2", "b4"} <= {m.get("id") for m in messages})
        await until(lambda: messages[-1] == state | {"rev": 4})
        assert messages[-1] == state | {"rev": 4}
        await bench.ask(*[STOP] * 101)
        await bench.heard(len(messages) + 101)
        bench.left.put_nowait("host_ended")
        assert (await bench.ended, bench.said) == ("host_ended", ["linked"])
        assert messages[6] == FROM_PC["too many commands"] | {"id": "b4", "rev": 1}
        assert "b3" not in [each.get("id") for each in messages]
        assert messages[-1] == FROM_PC["the person pressed stop"]

    monkeypatch.setattr(Link, "end", end)
    between(request, said)


def test_an_app_that_is_back_gives_its_caps_and_its_cut_snapshot_on_the_same_link(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = Registry({"skip": Bump, "pause": Bump}, (PlaybackState, QueueState), {})
    full = State().put(PlaybackState()).put(QueueState((*queued(["x" * 1100] * 1001),)))
    given = started(request, Keeper(registry, {}, full)), contract(registry)

    async def said(bench: Bench) -> None:
        await bench.heard(3)
        given[1]["commands"].pop("skip")
        cast(Any, bench.sent[0].transport).close()
        _, caps, shown, *again = await bench.heard(5)
        assert again == [caps | {"commands": ["pause"]}, shown]
        titles = [each["title"] for each in shown["state"]["queue"]["items"]]
        assert titles == ["x" * 1000] * len(titles) and 500 < len(titles) < 1000
        await bench.ask(SKIP)
        assert (await bench.heard(7))[-2]["error"]["key"] == "session.not_offered"
        bench.left.put_nowait("host_left")
        assert (await bench.ended, bench.said) == ("host_left", ["linked"])
        assert bench.relay.messages[7:] == [FROM_PC["the app closed"]]

    async def hurried(bench: Bench) -> None:
        heard, (socket, _) = await bench.heard(3), bench.relay.open[0]
        await bench.ask(*[SKIP] * 120)
        await until(lambda: bench.ended.done() or sum("ok" in m for m in heard) == 120)
        later = asyncio.get_running_loop().time() + 1
        monkeypatch.setattr(asyncio.get_running_loop(), "time", lambda: later)
        monkeypatch.setattr(Link, "end", AsyncMock(side_effect=asyncio.CancelledError))
        await bench.ask(*[SKIP] * 2)
        await until(lambda: False, 10**4)
        assert sum("ok" in m for m in heard) == 121
        bench.left.put_nowait("host_ended")
        await until(lambda: socket.closed)
        assert (await bench.ended, socket.close_code) == ("host_ended", 1000)

    monkeypatch.setattr("ritmelli.ports.session.local_app.sleep", Time().sleep)
    between(request, said, given)
    between(request, hurried, given)
