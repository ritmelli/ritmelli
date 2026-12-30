import asyncio
import gc
import json
from collections.abc import Awaitable, Callable
from functools import partial
from random import Random
from typing import Any

import pytest
from aiohttp import ClientWebSocketResponse, web
from aiohttp.test_utils import TestClient, TestServer
from pytest import MonkeyPatch

import ritmelli.features
from ritmelli.features.mix.state import MixState
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Role, State
from ritmelli.kernel.codec import Json, decode
from ritmelli.kernel.command import discover
from ritmelli.kernel.effect import EFFECT_PACKAGES, executors
from ritmelli.kernel.keeper import Keeper
from ritmelli.kernel.keeper_test import started
from ritmelli.transports import mock_link
from ritmelli.transports.http_local_test import Client

NINE = "pause resume skip previous volume play_queued remove move request".split()

SONG: dict[str, Json] = {
    "ref": "mock:one",
    "title": "One",
    "duration": 200.0,
    "channel": "Artist",
    "thumb": "one.jpg",
    "tempo": {"start": 90.0, "end": 91.5},
    "video": "abcdefghijk",
    "similar": True,
}
ITEM = {**SONG, "qid": "q1", "album_title": "First", "album_artist": "Artist"}
DECK: dict[str, Json] = {"status": "playing", "anchor": {"frame": 7, "seconds": 1.5}}
UNSEEN: dict[str, Json] = {"seed_title": "hidden", "from_youtube": True}
UNSEEN_ITEM = {**ITEM, **UNSEEN, "job": "hidden", "kind": "hidden", "pinned": True}
EMPTY = State().put(MixState(volume=0.2, monitor_volume=0.2))
STATE = EMPTY.put(decode(PlaybackState, {**DECK, "track": {**SONG, **UNSEEN}})).put(
    decode(QueueState, {"items": [UNSEEN_ITEM]})
)
LONG: dict[str, Json] = {"items": [{**ITEM, "title": Random(0).randbytes(2**18).hex()}]}
PLAYING = {**DECK, "track": SONG}
SEEN = {"playback": PLAYING, "queue": {"items": [ITEM]}, "mix": {"volume": 0.2}}

type Talk = Callable[[Client, Keeper], Awaitable[None]]
type Linked = Callable[..., None]


@pytest.fixture
def linked(
    request: pytest.FixtureRequest,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> Linked:
    async def serve(keeper: Keeper, talk: Talk) -> None:
        made = web.Application()
        mock_link.PageLink(keeper).join(made)
        async with TestClient(TestServer(made)) as http:
            await talk(http, keeper)

    def run(talk: Talk, state: State = STATE) -> None:
        found = executors("mock", EFFECT_PACKAGES)
        keeper = started(request, Keeper(discover(ritmelli.features), found, state))
        asyncio.run(serve(keeper, talk))
        keeper.submit("volume", {"level": 0.1}, Role.PC, "").result(5)
        gc.collect()
        assert (caplog.messages, capsys.readouterr().err) == ([], "")

    return run


def hop(monkeypatch: MonkeyPatch, seconds: float) -> None:
    now = (loop := asyncio.get_running_loop()).time
    monkeypatch.setattr(loop, "time", lambda: now() + seconds)


async def a_pass(http: Client) -> str:
    async with http.post("/link/pass") as reply:
        return (await reply.json())["pass"]


def hello(given: str, **other: object) -> str:
    said = {"type": "hello", "protocol": 1, "pass": given, **other}
    return json.dumps(said, ensure_ascii=False)


async def opened(http: Client, *texts: str | bytes) -> ClientWebSocketResponse:
    page = await http.ws_connect("/link/live", compress=15)
    for text in texts:
        await (page.send_str(text) if isinstance(text, str) else page.send_bytes(text))
    return page


async def heard(page: ClientWebSocketResponse, count: int = 1) -> list[Any]:
    return [await page.receive_json(timeout=5) for _ in range(count)]


async def closed(page: ClientWebSocketResponse) -> object:
    return (await page.receive(5)).data


async def changed(keeper: Keeper, count: int = 1) -> None:
    for _ in range(count):
        volume = {"level": keeper.snapshot().rev % 2}
        await asyncio.wrap_future(keeper.submit("volume", volume, Role.PC, ""))


async def frozen(http: Client, keeper: Keeper, n: int) -> list[ClientWebSocketResponse]:
    pages = [await opened(http, hello(await a_pass(http))) for _ in range(n)]
    while sum(c.writing_paused for c in http.server.handler.connections) < n:
        await changed(keeper)
        await asyncio.sleep(0.03)
    return pages


def test_each_page_hears_each_state(linked: Linked, monkeypatch: MonkeyPatch) -> None:
    async def talk(http: Client, keeper: Keeper) -> None:
        assert [await a_pass(http), await a_pass(http)] == ["mock-1", "mock-2"]
        pages = [await opened(http, hello(f"mock-{n}")) for n in (2, 1)]
        said = {"type": "state", "rev": 0, "state": SEEN, "age": None}
        for page in pages:
            assert page.compress == 15
            assert await heard(page, 3) == [
                {"type": "caps", "role": "remote", "commands": NINE},
                {"type": "status", "is": "on"},
                said,
            ]
        assert await closed(await opened(http, hello("mock-1"))) == 4401
        said["state"] = {**SEEN, "mix": {"volume": 0.5}}
        changes = (("volume", 0.5), ("monitor_volume", 0.1))
        (loop := asyncio.get_running_loop()).set_debug(True)
        asked = [keeper.submit(n, {"level": to}, Role.PC, "") for n, to in changes]
        each = [{**said, "rev": reply.result(5).rev} for reply in asked]
        loop.set_debug(False)
        assert [await heard(page, 2) for page in pages] == [each, each]
        late = await opened(http, hello(await a_pass(http)))
        assert (await heard(late, 3))[-1] == each[-1]
        await late.close()
        keeper.submit("volume", {"level": 0.3}, Role.PC, "")
        for page in pages:
            await heard(page)
            await page.close()
        written: list[object] = []
        monkeypatch.setattr(mock_link, "encode", written.append)
        keeper.submit("volume", {"level": 0.4}, Role.PC, "").result(5)
        await asyncio.sleep(0)
        assert written == []

    linked(talk)


def test_the_code_of_each_close(linked: Linked, monkeypatch: MonkeyPatch) -> None:
    async def talk(http: Client, keeper: Keeper) -> None:
        good = await a_pass(http)
        most = hello("é" * 2000).encode().ljust(4096).decode()
        for text, code in (
            ("hello", 4400),
            *((hello(good, protocol=p), 4426) for p in (2, 0)),
            (hello(good, protocol=2, type="later"), 4400),
            *((hello(good, protocol=p), 4400) for p in (1.0, True, "1")),
            (hello(good, **{"pass": 1}), 4400),
            (hello(good, later=float("nan")), 4400),
            *((hello(each), 4401) for each in (good[:-1], good.upper(), f"{good} ")),
            (most, 4401),
            (f"{most} ", 4400),
            (most + " " * 2**22, 4400),
            (hello(good).encode(), 4400),
        ):
            assert await closed(await opened(http, text)) == code, text[:99]
        chatty = await opened(http, hello(good), '{"type": "command", "name": "skip"}')
        await heard(chatty, 3)
        monkeypatch.setattr(mock_link, "MAX_BYTES", 2**20)
        assert await closed(await opened(http, "[" * 200_000)) == 4400
        hop(monkeypatch, 1)
        [stuck] = await frozen(http, keeper, 1)
        await chatty.send_str("{}")
        assert await closed(chatty) == 4400
        written: list[object] = [""]
        monkeypatch.setattr(mock_link, "encode", written.append)
        await stuck.send_str("{}")
        async with asyncio.timeout(5):
            while written:
                written.clear()
                await changed(keeper, 60)
        await http.session.close()

    linked(talk, EMPTY.put(decode(QueueState, LONG)))


def test_a_silent_page_falls_behind(linked: Linked, monkeypatch: MonkeyPatch) -> None:
    async def talk(http: Client, keeper: Keeper) -> None:
        immediate = partial(web.WebSocketResponse, writer_limit=1)
        monkeypatch.setattr(web, "WebSocketResponse", immediate)
        late = await opened(http)
        [writer] = http.server.handler.connections
        silent = await opened(http)
        hop(monkeypatch, 4.5)
        await silent.ping()
        await late.send_str(hello(await a_pass(http)))
        await heard(late, 3)
        hop(monkeypatch, 1)
        await silent.send_str(hello(await a_pass(http)))
        assert await closed(silent) == 4401
        hop(monkeypatch, 60)
        assert await heard(late, 3) == [{"type": "beat"}] * 3
        writer.pause_writing()
        reader = await opened(http, hello(await a_pass(http)))
        await heard(reader, 3)
        for rev in range(1, 67):
            assert writer.connected
            await changed(keeper)
            assert (await heard(reader))[0]["rev"] == rev
        assert (await heard(late))[0]["rev"] == 1
        assert await closed(late) is None

    linked(talk)


def test_the_app_stops_at_once_whatever_its_pages_do_or_did(linked: Linked) -> None:
    async def talk(http: Client, keeper: Keeper) -> None:
        await frozen(http, keeper, 1)
        await changed(keeper, 80)
        async with asyncio.timeout(2):
            while http.server.handler.connections:
                await asyncio.sleep(0.01)
        gone = await opened(http, hello(await a_pass(http)))
        await heard(gone)
        await gone.close()
        await frozen(http, keeper, 3)
        pages = [await opened(http), await opened(http, hello(await a_pass(http)))]
        await heard(pages[1], 3)
        keeper.submit("volume", {"level": 0.5}, Role.PC, "")
        await heard(pages[1])
        await asyncio.wait_for(http.server.close(), 1.4)
        async with TestClient(TestServer(http.app)) as port:
            await opened(port)
            assert {await closed(p) for p in (*pages, await opened(port))} == {1001}
            await asyncio.wait_for(port.server.handler.shutdown(), 1.4)

    linked(talk, EMPTY.put(decode(QueueState, LONG)))
