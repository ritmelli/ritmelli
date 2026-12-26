import asyncio
import json
from collections.abc import Awaitable, Callable
from hashlib import sha256
from pathlib import Path
from secrets import token_urlsafe
from typing import Any

import pytest
from aiohttp import ClientWebSocketResponse as Dialed
from aiohttp import WebSocketError, WSMessageTypeError, WSMsgType, web
from aiohttp.test_utils import TestClient, TestServer

type Client = TestClient[web.Request, web.Application]
type Socket = web.WebSocketResponse
type Held = tuple[Socket, asyncio.Transport]

FILE = Path(__file__).with_name("session-v1.json")
SHA256 = "01a7a6cf8202eebcb669e52bb6efc16d9d1504406a8d7936c42ec69e456c52a9"
SHARED: dict[str, Any] = json.loads(FILE.read_text("utf-8"))
LIMITS: dict[str, Any] = SHARED["limits"]
FROM_PC = {each["name"]: each["message"] for each in SHARED["from_pc"]}
FROM_SERVER = {each["name"]: each["message"] for each in SHARED["from_server"]}
TYPES = {each["type"] for each in FROM_PC.values()}
HELLO: dict[str, Any] = FROM_PC["hello with an invite"]
AGAIN: dict[str, Any] = FROM_PC["hello after a drop"]
CAPS: dict[str, Any] = FROM_PC["caps"]
MUTED: dict[str, Any] = FROM_SERVER["the microphone is muted in the call"]
REFUSED: dict[str, Any] = FROM_SERVER["the app answered with another role"]
INVITE = "/session/v1/invite"
LINK = "/session/v1/link"


def read(text: str, /) -> dict[str, Any]:
    message: Any = json.loads(text)
    match message:
        case {"type": str(later)} if later not in TYPES:
            return message
        case {"type": "hello", "protocol": int(other)} if other != SHARED["protocol"]:
            raise WebSocketError(4426, "protocol")
        case {"rev": bool()} | {"type": "hello", "invite": _, "resume": _}:
            pass
        case (
            {"type": "hello", "protocol": int(), "app": str(), "invite": str()}
            | {"type": "hello", "protocol": int(), "app": str(), "resume": str()}
            | {"type": "caps", "role": str(), "commands": [*_]}
            | {"type": "state", "rev": int(), "state": {}}
            | {"type": "reply", "id": str(), "rev": int(), "ok": True}
            | {
                "type": "reply",
                "id": str(),
                "rev": int(),
                "ok": False,
                "error": {"key": str()},
            }
            | {"type": "end", "reason": "host_ended" | "host_left"}
        ) if all(isinstance(each, str) for each in message.get("commands", [])):
            return message
        case _:
            pass
    raise WebSocketError(4400, "message")


class Relay(TestServer):
    """One session of the server on 127.0.0.1. A test acts on the last of open."""

    def __init__(self) -> None:
        app = web.Application()
        app.router.add_route("*", "/session/v1/{what:invite|link}", self.served)
        super().__init__(app)
        self.requests: list[web.Request] = []
        self.messages: list[dict[str, Any]] = []
        self.live = {("invite", HELLO["invite"])}
        self.open: list[Held] = []
        self.resume = ""
        self.redirect = ""
        self.sees_drops = True

    async def served(self, request: web.Request) -> web.StreamResponse:
        self.requests.append(request)
        if self.redirect:
            raise web.HTTPFound(self.redirect)
        if request.path == INVITE:
            return await self.shown(request)
        socket = web.WebSocketResponse(max_msg_size=LIMITS["text_message_bytes"] + 1)
        await socket.prepare(request)
        assert request.transport is not None
        held, code = (socket, request.transport), 1000
        try:
            await self.follow(held)
        except WebSocketError as refused:
            code = refused.code
        except (OSError, WSMessageTypeError, json.JSONDecodeError):
            code = 4400
        finally:
            if self.sees_drops:
                self.open = [each for each in self.open if each != held]
        await socket.close(code=code)
        return socket

    async def shown(self, request: web.Request) -> web.Response:
        body = await request.read()
        asked = json.loads(body if len(body) <= LIMITS["invite_body_bytes"] else "{}")
        example = SHARED["invite"][("invite", asked.get("invite")) not in self.live]
        return web.json_response(example["body"], status=example["status"])

    async def follow(self, held: Held) -> None:
        socket, _ = held
        self.open.append(held)
        async with asyncio.timeout(LIMITS["hello_within_s"]):
            hello = await self.heard(socket, "hello")
        if self.live.isdisjoint(hello.items()):
            raise WebSocketError(4401, "secret")
        resume = token_urlsafe(32)
        self.live.add(("resume", resume))
        await socket.send_json(FROM_SERVER["welcome"] | {"resume": resume})
        said = await self.heard(socket, "caps")
        if ("resume", resume) not in self.live:
            raise WebSocketError(4401, "secret")
        self.resume = resume
        mine = self.live = {("resume", resume)}
        older, self.open = [each for each in self.open if each != held], [held]
        for old, _ in older:
            await old.close()
        await socket.send_json(MUTED)
        while said["type"] != "caps" or said["role"] == "remote":
            said = await self.heard(socket, "caps", "state", "reply", "end")
            if said["type"] == "end":
                mine.clear()
        mine.clear()
        await socket.send_json(REFUSED)

    async def heard(self, socket: Socket, /, *due: str) -> dict[str, Any]:
        while True:
            message: dict[str, Any] = await socket.receive_json(loads=read)
            self.messages.append(message)
            if message["type"] in due:
                return message
            if message["type"] in TYPES:
                raise WebSocketError(4400, "order")


def talk(said: Callable[[Relay, Client], Awaitable[None]], /) -> None:
    async def served() -> None:
        async with TestClient(relay := Relay()) as pc:
            await said(relay, pc)

    asyncio.run(served())


async def dialed(pc: Client, *sent: object) -> Dialed:
    socket = await pc.ws_connect(LINK)
    for each in sent:
        await socket.send_str(each if isinstance(each, str) else json.dumps(each))
    return socket


async def linked(relay: Relay, pc: Client) -> Dialed:
    socket = await dialed(pc, AGAIN | dict(relay.live) if relay.resume else HELLO)
    assert (await socket.receive_json())["type"] == "welcome"
    await socket.send_json(CAPS)
    assert await socket.receive_json() == MUTED
    return socket


async def closed(socket: Dialed, /) -> int | None:
    while not socket.closed:
        await socket.receive()
    return socket.close_code


def test_the_file_is_the_agreed_one_and_an_invite_shows_its_place_until_used() -> None:
    async def said(relay: Relay, pc: Client) -> None:
        async def shown(asked: dict[str, str]) -> tuple[int, dict[str, Any]]:
            async with pc.post(INVITE, json=asked) as reply:
                return reply.status, await reply.json()

        for each in SHARED["invite"]:
            assert await shown(each["request"]) == (each["status"], each["body"])
        asked = {"invite": HELLO["invite"], "later": ""}
        room = " " * (LIMITS["invite_body_bytes"] - len(json.dumps(asked)))
        got = [(await shown(asked | {"later": each}))[0] for each in (room, room + " ")]
        assert got == [200, 404]
        link = await dialed(pc, HELLO, CAPS | {"role": "pc"})
        assert [await link.receive_json() for _ in range(3)][1:] == [MUTED, REFUSED]
        assert await shown({"invite": HELLO["invite"]}) == (404, {})

    assert sha256(FILE.read_bytes()).hexdigest() == SHA256
    talk(said)


def test_caps_take_over_and_an_end_is_final(caplog: pytest.LogCaptureFixture) -> None:
    async def said(relay: Relay, pc: Client) -> None:
        lost = (await (await dialed(pc, HELLO)).receive_json())["resume"]
        again = await (await dialed(pc, AGAIN | {"resume": lost})).receive_json()
        assert again | {"resume": ""} == FROM_SERVER["welcome"] | {"resume": ""}
        assert again["resume"] != lost
        new = await linked(relay, pc)
        for dead in (HELLO, AGAIN | {"resume": lost}):
            assert await closed(await dialed(pc, dead)) == 4401
        await new.send_json(FROM_PC["nothing playing"])
        for last in (FROM_PC["the person pressed stop"], CAPS | {"role": "pc"}):
            old, new = new, await dialed(pc, AGAIN | {"resume": relay.resume})
            assert (await new.receive_json())["type"] == "welcome"
            assert len(relay.open) == 2
            await new.send_json(CAPS)
            await old.send_json(last)
            muted, code = await asyncio.gather(new.receive_json(), closed(old))
            assert (muted, code) == (MUTED, 1000)
        late = await dialed(pc, AGAIN | {"resume": relay.resume})
        assert (await late.receive_json())["type"] == "welcome"
        sent = [each for each in FROM_PC.values() if each["type"] != "hello"]
        for each in sent:
            await new.send_json(each)
        await new.close()
        assert (relay.messages[-len(sent) :], caplog.records) == (sent, [])
        await late.send_json(CAPS)
        assert await closed(late) == 4401

    talk(said)


def test_a_broken_message_closes_with_its_code(monkeypatch: pytest.MonkeyPatch) -> None:
    async def said(relay: Relay, pc: Client) -> None:
        [later] = [each["message"] for each in SHARED["unknown_from_pc"]]
        broken = [(each["text"], each["close"]) for each in SHARED["refused_from_pc"]]
        for each in {tuple(each): each for each in FROM_PC.values()}.values():
            nulls = [each | {key: None} for key in each if key != "data"]
            broken += [(json.dumps(null), 4400) for null in nulls]
        for text, close in broken:
            assert await closed(await dialed(pc, later, text)) == close
            link = await linked(relay, pc)
            await link.send_str(text)
            assert await closed(link) == close
        link = await dialed(pc)
        await link.send_bytes(json.dumps(later).encode())
        assert await closed(link) == 4400
        assert await closed(await dialed(pc, AGAIN | dict(relay.live), HELLO)) == 4400
        link = await linked(relay, pc)
        await link.send_json(CAPS | {"role": "pc"})
        assert (await link.receive_json(), await closed(link)) == (REFUSED, 1000)
        assert await closed(await dialed(pc, AGAIN | {"resume": relay.resume})) == 4401
        monkeypatch.setitem(LIMITS, "text_message_bytes", len(json.dumps(later)))
        assert await closed(await dialed(pc, later, json.dumps(later) + " ")) == 1009
        monkeypatch.setitem(LIMITS, "hello_within_s", 0.05)
        assert await closed(await dialed(pc, later)) == 4400

    talk(said)


def test_a_test_can_redirect_the_link_and_cut_it_seen_or_not() -> None:
    async def said(relay: Relay, pc: Client) -> None:
        for relay.sees_drops in (True, False):
            link = await linked(relay, pc)
            relay.open[-1][1].abort()
            assert (await link.receive()).type is WSMsgType.CLOSED
            await (await dialed(pc, AGAIN | dict(relay.live))).receive_json()
            assert len(relay.open) == (1 if relay.sees_drops else 2)
        assert (await pc.get(f"{LINK}s")).status == 404
        relay.redirect = "http://127.0.0.1:1/elsewhere"
        async with pc.get(LINK, allow_redirects=False) as reply:
            assert reply.headers["Location"] == relay.redirect
        assert (reply.status, relay.requests[-1].path) == (302, LINK)

    talk(said)
