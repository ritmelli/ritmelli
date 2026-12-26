import asyncio
import json
from collections.abc import Awaitable, Callable
from hashlib import sha256
from pathlib import Path
from secrets import token_urlsafe
from typing import Any, cast

import pytest
from aiohttp import ClientWebSocketResponse as Dialed
from aiohttp import WebSocketError, WSMessageTypeError, web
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
LATER: dict[str, Any] = SHARED["unknown_from_pc"][0]["message"]
LINK = "/session/v1/link"


def read(text: str, /) -> dict[str, Any]:
    message: Any = json.loads(text)
    match message:
        case {"type": str(later)} if later not in TYPES:
            return message
        case {"type": "hello", "protocol": int(other)} if other != SHARED["protocol"]:
            raise WebSocketError(4426, "protocol")
        case {"rev": bool()} | {"type": "hello", "invite": _, "resume": _}:
            raise WebSocketError(4400, "message")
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
            raise WebSocketError(4400, "message")


class Relay(TestServer):
    """One session. Accepts more than the real relay. Tests act on the last of open."""

    def __init__(self) -> None:
        app = web.Application()
        app.router.add_get(LINK, self.served)
        super().__init__(app)
        self.messages: list[dict[str, Any]] = []
        self.live = {("invite", HELLO["invite"]): ""}
        self.open: list[Held] = []
        self.holder: Held | None = None
        self.resume = ""

    async def served(self, request: web.Request) -> web.StreamResponse:
        socket = web.WebSocketResponse(max_msg_size=LIMITS["text_message_bytes"] + 1)
        await socket.prepare(request)
        assert request.transport is not None
        held = socket, request.transport
        code = 1000
        try:
            await self.follow(held)
        except WebSocketError as refused:
            code = refused.code
        except (OSError, WSMessageTypeError, json.JSONDecodeError):
            code = 4400
        finally:
            self.open = [each for each in self.open if each != held]
        await socket.close(code=code)
        return socket

    async def follow(self, held: Held) -> None:
        socket, _ = held
        self.open.append(held)
        async with asyncio.timeout(LIMITS["hello_within_s"]):
            hello = await self.heard(socket, "hello")
        used = next((each for each in self.live if each in hello.items()), None)
        if used is None:
            raise WebSocketError(4401, "secret")
        for each, giver in [*self.live.items()]:
            if giver and each != used and (self.live[used] or giver == used[1]):
                del self.live[each]
        self.live["resume", resume := token_urlsafe(32)] = used[1]
        await socket.send_json(FROM_SERVER["welcome"] | {"resume": resume})
        said = await self.heard(socket, "caps")
        if ("resume", resume) not in self.live or resume in self.live.values():
            raise WebSocketError(4401, "secret")
        self.resume = resume
        mine = self.live = {("resume", resume): ""} if said["role"] == "remote" else {}
        old, self.holder = self.holder, held
        if old:
            await old[0].close()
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
    socket = await dialed(pc, AGAIN | dict([*relay.live]) if relay.resume else HELLO)
    assert (await socket.receive_json())["type"] == "welcome"
    await socket.send_json(CAPS)
    assert await socket.receive_json() == MUTED
    return socket


async def closed(socket: Dialed, /) -> int | None:
    while not socket.closed:
        await socket.receive()
    return socket.close_code


def test_the_file_is_the_agreed_one_and_the_last_welcome_takes_the_place() -> None:
    async def said(relay: Relay, pc: Client) -> None:
        for used, order in ((0, 1), (0, -1), (-1, 1), (-1, -1)):
            relay.live["invite", HELLO["invite"]] = ""
            links: list[Dialed] = []
            secrets = [HELLO]
            for _ in range(3):
                links.append(await dialed(pc, secrets[used]))
                given = (await links[-1].receive_json())["resume"]
                secrets.append(AGAIN | {"resume": given})
            for dead in secrets[1 : used + 3]:
                assert await closed(await dialed(pc, dead)) == 4401
            for link in links[::order]:
                await link.send_json(LATER)
                await link.send_json(CAPS)
                due = json.dumps(MUTED) if link is links[-1] else 4401
                assert (await link.receive()).data == due
        link = await dialed(pc, AGAIN | {"resume": relay.resume}, CAPS | {"role": "pc"})
        assert [await link.receive_json() for _ in range(3)][1:] == [MUTED, REFUSED]

    assert sha256(FILE.read_bytes()).hexdigest() == SHA256
    talk(said)


def test_caps_take_over_and_an_end_is_final(caplog: pytest.LogCaptureFixture) -> None:
    async def said(relay: Relay, pc: Client) -> None:
        lost = (await (await dialed(pc, HELLO)).receive_json())["resume"]
        for _ in range(2):
            again = await (await dialed(pc, AGAIN | {"resume": lost})).receive_json()
            assert again | {"resume": ""} == FROM_SERVER["welcome"] | {"resume": ""}
        new = await linked(relay, pc)
        for dead in (HELLO, HELLO | {"invite": relay.resume}, AGAIN | {"resume": lost}):
            assert await closed(await dialed(pc, dead)) == 4401
        state = FROM_PC["nothing playing"] | {"protocol": 2}
        for each in (CAPS, FROM_PC["a reply with data"], state):
            await new.send_json(each)
        for last in (FROM_PC["the person pressed stop"], CAPS | {"role": "pc"}):
            old, new = new, await dialed(pc, AGAIN | {"resume": relay.resume})
            assert (await new.receive_json())["type"] == "welcome"
            for held, message in zip(relay.open[:-3:-1], (CAPS, last), strict=True):
                wire = cast(Any, held[1].get_protocol())
                text = json.dumps(message)
                wire.data_received(bytes([0x81, len(text)]) + text.encode())
            muted, code = await asyncio.gather(new.receive_json(), closed(old))
            assert (muted, code) == (MUTED, 1000)
        chain = [relay.resume]
        for used in (0, 1, 0):
            late = await dialed(pc, AGAIN | {"resume": chain[used]})
            chain.append((await late.receive_json())["resume"])
        assert [each for _, each in relay.live] == [chain[0], *chain[2:]]
        sent = [LATER, *(each for each in FROM_PC.values() if each["type"] != "hello")]
        for each in sent:
            await new.send_json(each)
        await new.close()
        assert relay.messages[-len(sent) :] == sent
        assert caplog.records == []
        await late.send_json(CAPS)
        assert await closed(late) == 4401
        relay.live["resume", relay.resume] = ""
        for text in (json.dumps(CAPS), json.dumps(CAPS | {"role": "pc"})):
            old = await linked(relay, pc)
            await (await dialed(pc, AGAIN | {"resume": relay.resume})).receive_json()
            wire = cast(Any, relay.open[-1][1])
            wire.get_protocol().data_received(bytes([0x81, len(text)]) + text.encode())
            wire.abort()
            assert (await old.receive()).data == 1000
        assert await closed(await dialed(pc, AGAIN | {"resume": relay.resume})) == 4401

    talk(said)


def test_a_broken_message_closes_with_its_code(monkeypatch: pytest.MonkeyPatch) -> None:
    async def said(relay: Relay, pc: Client) -> None:
        broken = [(each["text"], each["close"]) for each in SHARED["refused_from_pc"]]
        for each in {tuple(each): each for each in FROM_PC.values()}.values():
            nulls = [each | {key: None} for key in each if key != "data"]
            broken += [(json.dumps(null), 4400) for null in nulls]
        refusal = FROM_PC["a command the app refuses"] | {"error": {"key": None}}
        broken.append((json.dumps(refusal), 4400))
        broken.append((json.dumps(HELLO | AGAIN | {"protocol": 2}), 4426))
        early = [(each, HELLO) for each in FROM_PC.values() if each["type"] != "hello"]
        early += [(HELLO, each) for each in FROM_PC.values() if each["type"] != "caps"]
        later = [(first, LATER, second) for first, second in early]
        for sent in (*early, *later, (HELLO, CAPS, HELLO)):
            assert await closed(await dialed(pc, *sent)) == 4400
        for text, close in broken:
            assert await closed(await dialed(pc, LATER, text)) == close
            link = await linked(relay, pc)
            await link.send_str(text)
            assert await closed(link) == close
        link = await linked(relay, pc)
        waits = await dialed(pc, AGAIN | {"resume": relay.resume})
        await waits.send_bytes(json.dumps(LATER).encode())
        assert len(relay.open) == 2
        assert await closed(waits) == 4400
        await link.send_json(HELLO | AGAIN | CAPS | {"role": "pc"})
        assert await link.receive_json() == REFUSED
        assert await closed(link) == 1000
        assert await closed(await dialed(pc, AGAIN | dict([*relay.live]))) == 4401
        monkeypatch.setitem(LIMITS, "text_message_bytes", len(json.dumps(LATER)))
        assert await closed(await dialed(pc, LATER, json.dumps(LATER) + " ")) == 1009
        monkeypatch.setitem(LIMITS, "hello_within_s", 0.05)
        assert await closed(await dialed(pc, LATER)) == 4400

    talk(said)
