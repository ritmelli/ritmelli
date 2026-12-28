import asyncio
import json
import struct
from collections.abc import Awaitable, Callable
from hashlib import sha256
from itertools import count, product
from pathlib import Path
from secrets import token_urlsafe
from time import monotonic
from typing import Any, cast

import pytest
from aiohttp import ClientWebSocketResponse as Dialed
from aiohttp import WebSocketError, WSMessageTypeError, WSServerHandshakeError, web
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
INVITE = "/session/v1/invite"
AUDIO = "/session/v1/audio"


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


def sounds(data: bytes, at: int, most: float, /) -> tuple[list[bytes], int]:
    """The audio frames of a message, and the sample the audio is at after them."""
    least, longest = LIMITS["audio_block_samples"]
    frames: list[bytes] = []
    while data or not frames:
        tag, size = struct.unpack_from("<4sI", data)
        frame, data = data[: 8 + size], data[8 + size :]
        speaker, start, sound = 0, at, 0
        match tag:
            case b"PCM " if size - 10 in range(2 * least, 2 * longest + 1, 2):
                sound = size - 10
                speaker, start = struct.unpack(f"<Hq{sound}x", frame[8:])
            case b"TIME":
                (start,) = struct.unpack("<q", frame[8:])
            case b"PART":
                (speaker,) = struct.unpack("<H", frame[8:])
            case _:
                raise WebSocketError(4400, "frame")
        if len(frame) != 8 + size or speaker or start < at or start + sound // 2 > most:
            raise WebSocketError(4400, "order")
        at = start + sound // 2
        frames.append(frame)
    return frames, at


class Relay(TestServer):
    """One session. Accepts more than the real relay. Tests act on the last of open,
    and on audio."""

    def __init__(self) -> None:
        app = web.Application()
        app.router.add_post(INVITE, self.served)
        app.router.add_get(LINK, self.served)
        app.router.add_get(AUDIO, self.served)
        super().__init__(app)
        self.requests: list[web.Request] = []
        self.messages: list[dict[str, Any]] = []
        self.frames: list[bytes] = []
        self.live = {("invite", HELLO["invite"]): ""}
        self.open: list[Held] = []
        self.holder: Held | None = None
        self.audio: Held | None = None
        self.resume = ""
        self.redirect = ""
        self.audio_answer = 0
        self.sees_drops = True
        self.now: Callable[[], float] = monotonic

    async def served(self, request: web.Request) -> web.StreamResponse:
        self.requests.append(request)
        if self.redirect:
            raise web.HTTPFound(self.redirect)
        if request.path == INVITE:
            return await self.shown(request)
        audio = request.path == AUDIO
        known = request.headers.get("Authorization") == f"Bearer {self.resume}"
        stands = ("resume", self.resume) in self.live and self.holder in self.open
        answer = self.audio_answer if known and stands else 401
        if audio and answer in (401, 429):
            return web.Response(status=answer)
        most = LIMITS["audio_message_bytes" if audio else "text_message_bytes"]
        socket = web.WebSocketResponse(max_msg_size=most + 1, compress=not audio)
        await socket.prepare(request)
        assert request.transport is not None
        held = socket, request.transport
        code = 1000
        try:
            await (self.listen(held) if audio else self.follow(held))
        except WebSocketError as refused:
            code = refused.code
        except (OSError, WSMessageTypeError, json.JSONDecodeError, struct.error):
            code = 4400
        finally:
            if self.sees_drops:
                self.open = [each for each in self.open if each != held]
                if held == self.audio:
                    self.audio = None
                if held == self.holder:
                    await self.swap_audio(None)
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
        self.open = [each for each in self.open if each != old]
        try:
            await self.swap_audio(None)
        finally:
            if old:
                await old[0].close()
        await socket.send_json(MUTED)
        while said["type"] != "caps" or said["role"] == "remote":
            said = await self.heard(socket, "caps", "state", "reply", "end")
            if said["type"] == "end":
                mine.clear()
                await self.swap_audio(None)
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

    async def listen(self, held: Held) -> None:
        opened, at = self.now(), 0
        if self.audio_answer:
            raise WebSocketError(self.audio_answer, "asked by the test")
        await self.swap_audio(held)
        while True:
            data = await held[0].receive_bytes()
            ahead = self.now() - opened + LIMITS["audio_ahead_s"]
            frames, at = sounds(data, at, ahead * LIMITS["audio_rate"])
            self.frames += frames

    async def swap_audio(self, held: Held | None) -> None:
        old, self.audio = self.audio, held
        if old:
            await old[0].close(code=1001)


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


async def welcomed(relay: Relay, pc: Client) -> Dialed:
    socket = await dialed(pc, AGAIN | dict([*relay.live]) if relay.resume else HELLO)
    assert (await socket.receive_json())["type"] == "welcome"
    return socket


async def linked(relay: Relay, pc: Client) -> Dialed:
    socket = await welcomed(relay, pc)
    await socket.send_json(CAPS)
    assert await socket.receive_json() == MUTED
    return socket


def framed(part: str, /) -> list[bytes]:
    return [bytes.fromhex(each["hex"]) + bytes(each["zeros"]) for each in SHARED[part]]


def block(at: int, samples: int, /) -> bytes:
    start = struct.pack("<4sIHq", b"PCM ", 10 + 2 * samples, 0, at)
    return start + b"\1\2" * samples


def stamp(at: int, /) -> bytes:
    return struct.pack("<4sIq", b"TIME", 8, at)


async def listening(pc: Client, key: str | None, *sent: bytes) -> Dialed:
    headers = {} if key is None else {"Authorization": key}
    socket = await pc.ws_connect(AUDIO, headers=headers)
    for each in sent:
        await socket.send_bytes(each)
    return socket


async def with_audio(relay: Relay, pc: Client) -> tuple[Dialed, Dialed]:
    link = await linked(relay, pc)
    return link, await listening(pc, f"Bearer {relay.resume}")


async def barred(pc: Client, status: int, *keys: str | None) -> None:
    for each in keys:
        with pytest.raises(WSServerHandshakeError) as refused:
            await listening(pc, each)
        assert refused.value.status == status


async def ended(way: str, socket: Dialed, held: Held, /) -> None:
    if way == "cut":
        held[1].abort()
    elif way == "goodbye":
        await socket.close()
    else:
        await socket.send_str("{")
    assert (await socket.receive()).data == (4400 if way == "broken" else None)


def put(held: Held, message: dict[str, Any], /) -> None:
    """Hands the fake a message of a link at once, with no turn of the loop."""
    text = json.dumps(message)
    wire = cast(Any, held[1].get_protocol())
    wire.data_received(bytes([0x81, len(text)]) + text.encode())


async def dropped_over(relay: Relay, pc: Client, role: str, /) -> list[Any]:
    """What a link and its audio get from a new link that drops right after its caps."""
    old, audio = await with_audio(relay, pc)
    was = relay.holder
    await welcomed(relay, pc)
    put(relay.open[-1], CAPS | {"role": role})
    relay.open[-1][1].abort()
    got = [(await each.receive()).data for each in (old, audio)]
    assert was not in relay.open
    return got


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
        assert (len(relay.requests), len(relay.messages)) == (19, 44)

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
                put(held, message)
            muted, code = await asyncio.gather(new.receive_json(), closed(old))
            assert (muted, code) == (MUTED, 1000)
        chain = [relay.resume]
        for used in (0, 1, 0):
            late = await dialed(pc, AGAIN | {"resume": chain[used]})
            chain.append((await late.receive_json())["resume"])
        assert [each for _, each in relay.live] == [chain[0], *chain[2:]]
        sent = [LATER, *(each for each in FROM_PC.values() if each["type"] != "hello")]
        sent += sent[::-1]
        for each in sent:
            await new.send_json(each)
        await new.close()
        assert relay.messages[-len(sent) :] == sent
        assert caplog.records == []
        await late.send_json(CAPS)
        assert await closed(late) == 4401
        relay.live["resume", relay.resume] = ""
        for message in (CAPS, CAPS | {"role": "pc"}):
            old = await linked(relay, pc)
            await (await dialed(pc, AGAIN | {"resume": relay.resume})).receive_json()
            put(relay.open[-1], message)
            relay.open[-1][1].abort()
            assert (await old.receive()).data == 1000
        assert await closed(await dialed(pc, AGAIN | dict([*relay.live]))) == 4401
        relay.live["resume", relay.resume] = ""
        got = [await dropped_over(relay, pc, role) for role in ("remote", "pc")]
        relay.live["resume", relay.resume] = ""
        relay.sees_drops = False
        got += [await dropped_over(relay, pc, role) for role in ("remote", "pc")]
        assert got == [[1000, 1001]] * 4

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
        assert relay.messages[-1] == HELLO
        for text, close in broken:
            assert await closed(await dialed(pc, LATER, text)) == close
            link, audio = await with_audio(relay, pc)
            await link.send_str(text)
            assert await closed(link) == close
            assert (await audio.receive()).data == 1001
        link, audio = await with_audio(relay, pc)
        waits = await dialed(pc, AGAIN | {"resume": relay.resume})
        await waits.send_bytes(json.dumps(LATER).encode())
        assert len(relay.open) == 2
        assert (await closed(waits), relay.audio is None) == (4400, False)
        await link.send_json(CAPS)
        await link.send_json(HELLO | AGAIN | CAPS | {"role": "pc"})
        assert await link.receive_json() == REFUSED
        assert await closed(link) == 1000
        assert (await audio.receive()).data == 1001
        assert await closed(await dialed(pc, AGAIN | dict([*relay.live]))) == 4401
        monkeypatch.setitem(LIMITS, "text_message_bytes", len(json.dumps(LATER)))
        assert await closed(await dialed(pc, LATER, json.dumps(LATER) + " ")) == 1009
        monkeypatch.setitem(LIMITS, "hello_within_s", 0.05)
        assert await closed(await dialed(pc, LATER)) == 4400

    talk(said)


def test_an_invite_shows_its_place_until_used_and_a_test_can_pick_an_answer() -> None:
    async def said(relay: Relay, pc: Client) -> None:
        async def shown(asked: dict[str, Any]) -> tuple[int, dict[str, Any]]:
            async with pc.post(INVITE, json=asked) as reply:
                return reply.status, await reply.json()

        live, *_ = SHARED["invite"]
        for each in SHARED["invite"]:
            assert await shown(each["request"]) == (each["status"], each["body"])
        assert [each.path for each in relay.requests] == [INVITE] * 3
        asked = live["request"] | {"later": ""}
        room = " " * (LIMITS["invite_body_bytes"] - len(json.dumps(asked)))
        got = [(await shown(asked | {"later": each}))[0] for each in (room, room + " ")]
        assert got == [200, 404]
        link = await welcomed(relay, pc)
        assert (await shown(live["request"]))[0] == 200
        await link.send_json(CAPS)
        assert await link.receive_json() == MUTED
        for asked in (
            live["request"],
            {"invite": relay.resume},
            {"resume": relay.resume},
        ):
            assert await shown(asked) == (404, {})
        mine = f"Bearer {relay.resume}"
        assert (await pc.get(AUDIO)).status == 401
        audio = await listening(pc, mine, stamp(0))
        for relay.sees_drops, relay.audio_answer in product((False, True), (401, 429)):
            await barred(pc, relay.audio_answer, mine, mine)
        for relay.audio_answer in (1001, 1013, 4400):
            picked = [await listening(pc, mine) for _ in range(2)]
            codes = [(await each.receive()).data for each in picked]
            assert codes == [relay.audio_answer] * 2
        await barred(pc, 401, mine[:-1])
        for name in ("caps", "nothing playing", "a reply with data"):
            await link.send_json(FROM_PC[name])
        await (await welcomed(relay, pc)).close()
        assert relay.audio
        await link.close()
        assert ((await audio.receive()).data, relay.frames) == (1001, [stamp(0)])
        relay.live = {("invite", "D" * 22): "", ("invite", "E" * 64): ""}
        for each, status in (
            ("D" * 22, 200),
            ("E" * 64, 200),
            ("d" * 22, 404),
            ("D" * 22 + " ", 404),
            (" " + "D" * 22, 404),
            ("E" * 63, 404),
            ("E" * 65, 404),
            ("", 404),
            (None, 404),
        ):
            assert (await shown({"invite": each}))[0] == status
        assert (await pc.get(INVITE)).status == 405
        relay.requests.clear()
        relay.redirect = "http://127.0.0.1:1/elsewhere"
        asks = [("POST", INVITE), ("GET", LINK), ("GET", AUDIO)]
        for way, path in asks:
            async with pc.request(way, f"{path}?last", allow_redirects=False) as reply:
                assert reply.headers["Location"] == relay.redirect
                assert reply.status == 302
        got = [(each.method, each.path_qs) for each in relay.requests]
        assert got == [(way, f"{path}?last") for way, path in asks]

    talk(said)


def test_the_audio_opens_and_closes_with_the_link_in_place() -> None:
    async def said(relay: Relay, pc: Client) -> None:
        await barred(pc, 401, "Bearer ")
        await linked(relay, pc)
        assert [each.path for each in relay.requests] == [AUDIO, LINK]
        mine, waits = f"Bearer {relay.resume}", await welcomed(relay, pc)
        for relay.sees_drops, relay.audio_answer in product((False, True), (1013, 0)):
            await barred(
                pc,
                401,
                *(f"Bearer {e}" for e in ([*relay.live][-1][1], AGAIN["resume"], "")),
                *(None, "", mine[:-1], f"{mine}x", mine.lower()),
                "Bearer" + mine[6:].swapcase(),
                *(e + relay.resume for e in ("", "bearer ", "Basic ", "Bearer  ")),
            )
        old, audio = [await listening(pc, mine, stamp(at)) for at in (240, 0)]
        assert [e.headers["Authorization"] for e in relay.requests[-2:]] == [mine] * 2
        assert (await old.receive()).data == 1001
        assert await waits.close() and relay.audio
        for up, way, sees, left in (
            (1, "cut", False, 2),
            (2, "goodbye", False, 3),
            (3, "broken", False, 4),
            (4, "cut", True, 3),
        ):
            link = await linked(relay, pc)
            assert ((await audio.receive()).data, relay.audio) == (1001, None)
            assert (len(relay.open), relay.frames) == (up, [stamp(240), stamp(0)])
            await barred(pc, 401, mine)
            audio = await listening(pc, f"Bearer {relay.resume}")
            relay.sees_drops = sees
            await ended(way, audio, relay.audio)
            assert (relay.audio is None) == sees
            audio = await listening(pc, f"Bearer {relay.resume}")
            await ended(way, link, relay.open[-1])
            await (await welcomed(relay, pc)).close()
            assert (
                len(relay.open),
                relay.audio is None or relay.audio[0].closed,
            ) == (left, sees)
            if way == "goodbye":
                old, audio = audio, await listening(pc, f"Bearer {relay.resume}")
                assert (await old.receive()).data == 1001
        assert (await audio.receive()).data == 1001
        for relay.sees_drops, relay.audio_answer in product((False, True), (1013, 0)):
            await barred(pc, 401, f"Bearer {relay.resume}")
        link, audio = await with_audio(relay, pc)
        relay.sees_drops = False
        await link.send_json(FROM_PC["the person pressed stop"])
        assert ((await audio.receive()).data, relay.audio) == (1001, None)
        for relay.sees_drops, relay.audio_answer in product((True, False), (1013, 0)):
            await barred(pc, 401, f"Bearer {relay.resume}")
        relay.live["invite", HELLO["invite"]] = relay.resume = ""
        link, audio = await with_audio(relay, pc)
        await link.send_json(CAPS | {"role": "pc"})
        assert (await link.receive_json(), await closed(link)) == (REFUSED, 1000)
        assert relay.audio and not relay.audio[0].closed and len(relay.open) == left + 1
        await barred(pc, 401, f"Bearer {relay.resume}")
        assert (len(relay.frames), len(relay.requests)) == (2, 91)

    talk(said)


def test_the_audio_takes_three_frames_in_order_and_on_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def said(relay: Relay, pc: Client) -> None:
        async def heard(*sent: bytes) -> tuple[int | None, list[bytes]]:
            relay.now = count(100).__next__
            relay.frames = []
            audio = await listening(pc, f"Bearer {relay.resume}", *sent)
            await audio.close()
            assert relay.audio is None
            return audio.close_code, relay.frames

        link, audio = await with_audio(relay, pc)
        await asyncio.sleep(0.05)
        await audio.send_bytes(stamp(48_240))
        await audio.send_bytes(stamp(1_440_000))
        assert (await closed(audio), relay.frames) == (4400, [stamp(48_240)])
        shared = sound, _, part = framed("audio_from_pc")
        still = stamp(2400)
        voice = [block(0, 2400), part, part, still, still, block(9000, 1001), part]
        for sent in (shared, voice, [block(71_760, 240)]):
            assert await heard(*sent) == await heard(b"".join(sent)) == (1000, sent)
        sent = [stamp(72_000), block(95_760, 240)]
        assert await heard(*sent) == (1000, sent)
        alone = [
            b"",
            *framed("audio_refused"),
            sound[:8] + b"\0\1" + sound[10:],
            *(part[:-2] + speaker for speaker in (b"\1\0", b"\0\1")),
            stamp(-1),
            stamp(72_001),
            block(-1, 240),
            block(0, 239),
            block(0, 2401),
            block(71_761, 240),
        ]
        for each in shared:
            longer = each[:4] + struct.pack("<I", len(each) - 7) + each[8:]
            alone += [each[:-1], each + b"\0", longer, longer + b"\0"]
        for tag in (b"HELO", b"JOIN", b"NOTE", b"END ", b"SAY ", b"QUIT", b"time"):
            alone += [tag + stamp(0)[4:], tag + part[4:]]
        for each in alone:
            assert await heard(each) == (4400, [])
        for *before, last in (
            [sound, sound],
            [sound, stamp(239)],
            [stamp(240), stamp(239)],
            [stamp(240), part, block(239, 240)],
            [stamp(72_000), stamp(96_001)],
        ):
            assert await heard(*before, last) == (4400, before)
            assert await heard(b"".join([*before, last])) == (4400, [])
        key = {"Authorization": f"Bearer {relay.resume}"}
        for path, compress in ((LINK, 15), (AUDIO, 0)):
            audio = await pc.ws_connect(path, headers=key, compress=15)
            assert audio.compress == compress
        await audio.send_str("{}")
        assert (await audio.receive()).data == 4400
        whole = b"".join(voice)
        monkeypatch.setitem(LIMITS, "audio_message_bytes", len(whole))
        assert await heard(whole) == (1000, voice)
        audio = await listening(pc, f"Bearer {relay.resume}", whole + b"\0")
        assert (await audio.receive()).data == 1009
        audio = await listening(pc, f"Bearer {relay.resume}")
        await link.send_json(FROM_PC["the app closed"])
        assert ((await audio.receive()).data, relay.frames) == (1001, voice)
        await barred(pc, 401, f"Bearer {relay.resume}")

    talk(said)
