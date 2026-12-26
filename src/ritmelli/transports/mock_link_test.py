import asyncio
import gc
import json
from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from aiohttp import ClientWebSocketResponse, web
from aiohttp.test_utils import TestClient, TestServer

import ritmelli.features
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import Role, State
from ritmelli.kernel.codec import Json, decode
from ritmelli.kernel.command import discover
from ritmelli.kernel.effect import EFFECT_PACKAGES, executors
from ritmelli.kernel.keeper import Keeper
from ritmelli.kernel.keeper_test import started
from ritmelli.transports import mock_link
from ritmelli.transports.http_local_test import Client
from ritmelli.transports.mock_link import PageLink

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
STATE = (
    State()
    .put(decode(PlaybackState, {**DECK, "track": {**SONG, **UNSEEN}}))
    .put(decode(QueueState, {"items": [UNSEEN_ITEM]}))
)
SEEN = {
    "playback": {**DECK, "track": SONG},
    "queue": {"items": [ITEM]},
    "mix": {"volume": 0.6},
}
LONG = State().put(QueueState((Entry("q1", "mock:one", "x" * 8_000_000),)))
HANDSHAKE = b"""GET /link/live HTTP/1.1\r
Host: page\r
Connection: Upgrade\r
Upgrade: websocket\r
Sec-WebSocket-Version: 13\r
Sec-WebSocket-Key: AAAAAAAAAAAAAAAAAAAAAA==\r
\r
"""
PING = b"\x89\x80" + bytes(4)

type Talk = Callable[[Client, Keeper], Awaitable[None]]
type Linked = Callable[..., None]


@pytest.fixture
def linked(
    request: pytest.FixtureRequest,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> Linked:
    async def serve(keeper: Keeper, talk: Talk) -> None:
        made = web.Application(handler_args={"handler_cancellation": True})
        PageLink(keeper).join(made)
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


async def hop(monkeypatch: pytest.MonkeyPatch, seconds: float) -> None:
    now = (loop := asyncio.get_running_loop()).time
    monkeypatch.setattr(loop, "time", lambda: now() + seconds)
    for _ in range(5):
        await asyncio.sleep(0)


async def a_pass(http: Client) -> str:
    async with http.post("/link/pass") as reply:
        return (await reply.json())["pass"]


def hello(given: str, **other: object) -> str:
    said = {"type": "hello", "protocol": 1, "pass": given, **other}
    return json.dumps(said, ensure_ascii=False)


async def opened(http: Client, *texts: str) -> ClientWebSocketResponse:
    page = await http.ws_connect("/link/live", compress=15, max_msg_size=0)
    for text in texts:
        await page.send_str(text)
    return page


async def heard(page: ClientWebSocketResponse, count: int = 1) -> list[Any]:
    return [await page.receive_json(timeout=5) for _ in range(count)]


async def closed(page: ClientWebSocketResponse) -> object:
    return (await page.receive(5)).data


async def unread(http: Client, given: str = "") -> asyncio.StreamWriter:
    reader, writer = await asyncio.open_connection(http.host, http.port)
    writer.write(HANDSHAKE)
    await reader.readuntil(b"\r\n\r\n")
    if given:
        text = hello(given).encode()
        writer.write(bytes([0x81, 0x80 + len(text), 0, 0, 0, 0]) + text)
        await reader.readuntil(b"caps")
    return writer


def test_a_good_hello_hears_the_caps_the_status_and_each_state(linked: Linked) -> None:
    async def talk(http: Client, keeper: Keeper) -> None:
        assert [await a_pass(http), await a_pass(http)] == ["mock-1", "mock-2"]
        pages = [await opened(http, hello(f"mock-{n}")) for n in (2, 1)]
        said = {"type": "state", "rev": 0, "state": SEEN, "age": None}
        for page in pages:
            assert await heard(page, 3) == [
                {"type": "caps", "role": "remote", "commands": []},
                {"type": "status", "is": "on"},
                said,
            ]
        said["state"] = {**SEEN, "mix": {"volume": 0.5}}
        for name, level in (("volume", 0.5), ("monitor_volume", 0.1)):
            reply = keeper.submit(name, {"level": level}, Role.PC, "")
            said["rev"] = (await asyncio.wrap_future(reply)).rev
            assert [await heard(page) for page in pages] == [[said], [said]]
        late = await opened(http, hello(await a_pass(http)))
        assert (await heard(late, 3))[-1] == said

    linked(talk)


def test_a_socket_closes_with_the_code_of_its_reason(
    linked: Linked, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def talk(http: Client, _keeper: Keeper) -> None:
        good = await a_pass(http)
        most = hello("é" * 2000)
        most += " " * (4096 - len(most.encode()))
        for text, code in (
            ("hello", 4400),
            (hello(good, protocol=2), 4426),
            (hello(good, protocol=2, type="later"), 4400),
            (hello(good, protocol=True), 4400),
            (hello(good, type="later"), 4400),
            (hello(good).replace("protocol", "version"), 4400),
            (hello(good, later=float("nan")), 4400),
            (hello(good, later=float("-inf")), 4400),
            (hello("mock-9"), 4401),
            (most, 4401),
            (f"{most} ", 4400),
            (most + " " * 2**22, 4400),
        ):
            assert await closed(await opened(http, text)) == code, text[:99]
        binary = await opened(http)
        await binary.send_bytes(hello(good).encode())
        assert await closed(binary) == 4400
        used = await opened(http, hello(good))
        await heard(used, 3)
        assert await closed(await opened(http, hello(good))) == 4401
        await used.send_json({"type": "command", "id": "1", "name": "skip", "args": {}})
        assert await closed(used) == 4400
        monkeypatch.setattr(mock_link, "MAX_BYTES", 2**20)
        assert await closed(await opened(http, "[" * 200_000)) == 4400

    linked(talk)


def test_a_page_has_5_s_to_say_hello(
    linked: Linked, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def talk(http: Client, _keeper: Keeper) -> None:
        late, silent = await opened(http), await opened(http)
        await hop(monkeypatch, 4.5)
        await late.send_str(hello(await a_pass(http)))
        await heard(late, 3)
        await hop(monkeypatch, 1)
        await silent.send_str(hello(await a_pass(http)))
        assert await closed(silent) == 4401

    linked(talk)


def test_the_app_stops_at_once_whatever_its_pages_do_or_did(linked: Linked) -> None:
    async def talk(http: Client, _keeper: Keeper) -> None:
        for given, more in (("", b""), ("", PING * 5), (await a_pass(http), b"")):
            gone = await unread(http, given)
            gone.write(more)
            gone.transport.abort()
        stuck = await unread(http, await a_pass(http))
        silent, page = await opened(http), await opened(http, hello(await a_pass(http)))
        await heard(page, 3)
        await http.server.close()
        assert [await closed(silent), await closed(page)] == [1001, 1001]
        stuck.close()

    linked(talk, LONG)
