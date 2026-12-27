import asyncio
import json
import random
from collections import Counter, defaultdict
from collections.abc import Awaitable, Callable
from functools import partial
from itertools import count
from typing import Any, NamedTuple
from unittest.mock import Mock

import pytest
from aiohttp import ClientWebSocketResponse, WebSocketError

from ritmelli.audio.effects import SetMusicGain
from ritmelli.features.mix.state import MixState
from ritmelli.features.mix.volume import Volume
from ritmelli.kernel import State
from ritmelli.kernel.command import Registry
from ritmelli.kernel.contract import contract
from ritmelli.kernel.effect import Effect, Executor
from ritmelli.kernel.keeper import Keeper
from ritmelli.kernel.keeper_test import started
from ritmelli.ports.session import child_test, cut, local_app, pace, relink, states
from ritmelli.ports.session.child_test import SKIP, STOP, Bench, between, until
from ritmelli.ports.session.commands import REPLIES_WAITING
from ritmelli.ports.session.local_app_test import planted
from ritmelli.ports.session.relay_test import AGAIN, FROM_SERVER, HELLO, SHARED, Relay
from ritmelli.ports.session.relink_test import Time
from ritmelli.storage.effects import SaveSettings

type Ask = tuple[str, dict[str, Any], dict[str, Any]]
type Call = Callable[..., Awaitable[Any]]

BACK = ["linked", "lost", "linked"]
SEED = 4821


def test_a_link_that_takes_no_more_drops_and_leaves_only_the_caps_to_the_next_one(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The link before it drops while aiohttp still packs a long snapshot."""
    given, sends = planted(request), ClientWebSocketResponse.send_str
    padding = f"{random.getrandbits(10**6):b}".translate({48: " ", 49: "\t"})
    packing, sockets = asyncio.Lock(), list[Any]()
    asks = [STOP | {"id": str(n)} for n in range(int(REPLIES_WAITING) + 1)]

    async def full(socket: Any, text: str, compress: int | None = None) -> None:
        sockets.extend([] if socket in sockets else [socket])
        if sockets[1:] == [socket] and ('"reply"' in text or '"pause"' in text):
            await asyncio.Event().wait()
        async with packing:
            await sends(socket, text + padding * ('"state"' in text), compress)

    async def sleep(time: Time, seconds: float) -> None:
        async with packing:
            time.at += seconds

    async def said(bench: Bench) -> None:
        await bench.heard(2)
        bench.relay.open[-1][1].close()
        messages = await bench.heard(5)
        for given[1]["commands"] in ({}, {"pause": {"roles": ["remote"]}}):
            bench.sent[-1].protocol.force_close()
            await bench.heard(7)
        await until(lambda: False, 1000)
        await bench.ask(*asks)
        async with packing:
            await until(lambda: bench.said[3:])
            given[1]["commands"].clear()
            bench.sent[-1].protocol.force_close()
            await until(lambda: False, 1000)
        await bench.heard(11)
        types = " ".join(each["type"] for each in messages)
        assert types == "hello caps hello caps state caps state hello caps caps state"
        assert messages[1] == messages[3] != messages[8] != messages[5] == messages[9]
        await bench.ask(*asks)
        await until(lambda: asks[-1]["id"] in [each.get("id") for each in messages])
        assert asks[-1]["id"] in [each.get("id") for each in messages]
        bench.left.put_nowait("host_ended")
        assert (await bench.ended, bench.said) == ("host_ended", [*BACK, *BACK[1:]])

    monkeypatch.setattr(local_app, "sleep", Time().sleep)
    monkeypatch.setattr(Time, "sleep", sleep)
    monkeypatch.setattr(ClientWebSocketResponse, "send_str", full)
    between(request, said, given)


def test_the_numbers_of_the_child_are_those_both_sides_share() -> None:
    waits, limits = relink.Waits(Time().clock), SHARED["limits"]
    ours = {
        "resume_within_s": relink.LOST_S,
        "retry_waits_s": [waits.after_drop() for _ in limits["retry_waits_s"]],
        "retry_reset_s": relink.STEADY_S,
        "queue_items": cut.QUEUE_ITEMS,
        "states_per_second": states.STATES_PER_SECOND,
        "commands_per_second": pace.COMMANDS_PER_SECOND,
        "command_burst": pace.COMMAND_BURST,
        "requests_per_minute": pace.REQUESTS_PER_MINUTE,
        "request_burst": pace.REQUEST_BURST,
        "song_changes_per_minute": pace.SONG_CHANGES_PER_MINUTE,
        "song_change_burst": pace.SONG_CHANGE_BURST,
    }
    assert ours == {name: limits[name] for name in ours}


def refusal(key: str) -> dict[str, Any]:
    return {"ok": False, "error": {"key": key, "params": {}}}


NOT_OFFERED = refusal("session.not_offered")
ASKS: list[Ask] = [
    ("volume", {"level": 0.0}, {"ok": True, "data": {"level": 0.0}}),
    ("volume", {"level": 0.5}, {"ok": True, "data": {"level": 0.5}}),
    ("volume", {}, refusal("volume.needs_level_or_step")),
    ("volume", {"level": "x"}, refusal("kernel.bad_argument")),
    ("skip", {}, NOT_OFFERED),
]
WAITING_AT_ONCE = 4
REPLIED = ["reply-lost", "reply", "all"]
BEFORE = "hello hello-lost welcome caps-lost caps commands state-lost state".split()
PLACES = [*BEFORE, *REPLIED]
CODES = 0, 0, 1000, 1001, 1013
ENDS: list[tuple[int, dict[str, Any] | str, str]] = [
    (4401, "", "expired"),
    (4426, "", "outdated"),
    *((code, "", "refused") for code in (4400, 1002, 1007, 1009)),
    *((0, m, m["reason"]) for m in FROM_SERVER.values() if m["type"] == "end"),
    (1000, SHARED["unknown_from_server"][1]["message"], "failed"),
    *((0, reason, reason) for reason in ("host_left", "host_ended")),
]


class Drop(NamedTuple):
    """The link drops by a close with a code or, for 0, a cut, which the relay may miss.
    The app answers from a place and some turns on, one per turn, from either side."""

    place: str
    code: int
    seen: bool
    asks: list[Ask]
    held_until: str
    side: int
    turns: int
    end: dict[str, Any] | str = ""


def drawn(draw: random.Random, place: str, code: int) -> Drop:
    replied = place in REPLIED
    places = ["", "hello", "welcome", "caps", "commands", "a later link"]
    asks = draw.choices(ASKS, k=draw.randint(replied, WAITING_AT_ONCE))
    held_until = draw.choice(places[: len(places) - replied])
    seen, side, turns = draw.random() < 0.5, draw.choice((0, -1)), draw.randrange(12)
    return Drop(place, code * (place != "hello"), seen, asks, held_until, side, turns)


class Dropping(Relay):
    """Drops each link as its plan says, and asks again what has no reply yet."""

    def __init__(self, plan: list[Drop], keeper: Keeper, ids: "count[int]") -> None:
        super().__init__()
        self.plan, self.ids, self.keeper, self.unsent = iter(plan), ids, keeper, 0
        self.secret, self.pairs = HELLO, list[tuple[object, object]]()
        self.dues = {"early": NOT_OFFERED | {"type": "reply", "id": "early"}}
        self.replies = defaultdict[str, list[dict[str, Any]]](list)
        self.posts, self.held = Counter[str](), list[asyncio.Event]()
        self.state, self.waiting = dict[str, Any](), dict[str, dict[str, Any]]()

    def posting(self, posts: Call) -> Call:
        async def post(app: Any, name: str, args: object, id_: str) -> Any:
            self.posts[id_] += 1
            answer = await posts(app, name, args, id_)
            self.held.append(gate := asyncio.Event())
            self.let_go("")
            try:
                await gate.wait()
            finally:
                self.held.remove(gate)
            return answer

        return post

    def let_go(self, place: str) -> None:
        if place == self.held_until:
            self.held_until, self.freeing = "", asyncio.create_task(self.free())

    async def free(self) -> None:
        for _ in range(self.here.turns):
            await asyncio.sleep(0)
        while self.held and not self.held_until:
            self.held[self.here.side].set()
            await asyncio.sleep(0)

    def sending(self, sends: Call) -> Call:
        async def send(socket: Any, text: str, compress: int | None = None) -> None:
            """The send of what a link drops on goes out, and does not return."""
            kind = json.loads(text)["type"]
            await sends(socket, text, compress)
            if kind in ("state", "reply") and self.here.place.startswith(kind):
                self.unsent += 1
                try:
                    await asyncio.Event().wait()
                finally:
                    self.unsent -= 1

        return send

    async def at(self, socket: Any, place: str) -> None:
        self.let_go(place)
        if place != self.here.place:
            return
        self.sees_drops = self.here.seen
        if isinstance(end := self.here.end, dict):
            await socket.send_json(end)
        elif end:
            self.left.put_nowait(end)
            return
        if self.here.code:
            raise WebSocketError(self.here.code, place)
        self.open[-1][1].close()
        if place != "hello":
            raise ConnectionResetError

    async def ask(self, socket: Any) -> None:
        for name, args, due in self.here.asks[: WAITING_AT_ONCE - len(self.waiting)]:
            id_ = str(next(self.ids))
            self.dues[id_] = {"type": "reply", "id": id_, **due}
            self.waiting[id_] = SKIP | {"id": id_, "name": name, "args": args}
        for each in [*self.waiting.values()]:
            await socket.send_json(each)

    async def heard(self, socket: Any, /, *due: str) -> dict[str, Any]:
        if due == ("caps",):
            self.secret = AGAIN | {"resume": [*self.live][-1][1]}
            await socket.send_json(SKIP | {"id": "early"})
            await self.at(socket, "welcome")
        elif due != ("hello",) and not self.linked:
            self.linked = True
            await self.at(socket, "caps")
            await self.ask(socket)
            await self.at(socket, "commands")
        message = await super().heard(socket, *due)
        kind, id_ = message["type"], message.get("id", "")
        if kind == "hello":
            self.here, self.linked, self.state = next(self.plan), False, {}
            self.held_until = self.here.held_until
            self.let_go("")
            self.pairs.append(((message, self.unsent), (self.secret, 0)))
        elif kind == "reply":
            self.replies[id_].append(message)
        last = kind != "reply" or [*self.waiting] == [id_]
        if last:
            await self.at(socket, f"{kind}-lost")
        self.waiting.pop(id_, None)
        self.state = message if kind == "state" else self.state
        if last:
            await self.at(socket, kind)
        rev, app = self.keeper.snapshot()
        newest = {"rev": rev, "state": {"mix": {"volume": app[MixState].volume}}}
        if self.state == {"type": "state", **newest} and not self.waiting:
            await self.at(socket, "all")
        return message

    async def checked(self, bench: Bench, links: int, reason: str) -> None:
        self.left, said = bench.left, bench.said
        ended, _ = await asyncio.wait({bench.ended}, timeout=5)
        which = f"seed {SEED}, link {len(self.requests)} of {links}: {self.here}"
        assert ended and bench.ended.result() == reason, which
        assert (len(self.requests), self.held) == (links, []), which
        assert [was for was, _ in self.pairs] == [due for _, due in self.pairs], which
        assert said == [BACK[n % 2] for n in range(len(said))], which
        for id_, replies in self.replies.items():
            due = self.dues[id_] | {"rev": replies[0]["rev"]}
            assert replies == [due] * len(replies), which
            assert self.posts[id_] == (due | NOT_OFFERED != due), which
        assert max(self.posts.values()) == 1, which


def planned(draw: random.Random, code: int, end: dict[str, Any] | str) -> list[Drop]:
    """The app is up on a link that waits for all, and the session ends on the last."""
    places = [*draw.choices(PLACES, k=draw.randrange(4)), "all"]
    places += draw.choices(PLACES, k=draw.randint(4, 12))
    last = drawn(draw, draw.choice(PLACES[1:]), code)._replace(end=end)
    return [*(drawn(draw, place, draw.choice(CODES)) for place in places), last]


def test_a_session_is_back_from_every_drop_until_its_end(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    draw, drops, ids = random.Random(SEED), Counter[str](), count(1)
    effects: list[type[Effect]] = [SetMusicGain, SaveSettings]
    silent = {each: Executor(each, "sound", Mock()) for each in effects}
    registry = Registry({"volume": Volume}, (MixState,), {})
    keeper = started(request, Keeper(registry, silent, State()))
    sends, posts = ClientWebSocketResponse.send_str, local_app.LocalApp.post
    for code, end, reason in ENDS:
        plan = planned(draw, code, end)
        for each in plan[:-1]:
            drops.update((each.place, f"seen {each.seen}", f"code {each.code}"))
        relay = Dropping(plan, keeper, ids)
        with monkeypatch.context() as patch:
            patch.setattr("gc.collect", Mock()) if end != ENDS[-1][1] else None
            patch.setattr("ritmelli.diagnostics.steps.Recent.refuse", Mock())
            patch.setattr(local_app.LocalApp, "post", relay.posting(posts))
            patch.setattr(ClientWebSocketResponse, "send_str", relay.sending(sends))
            said = partial(relay.checked, links=len(plan), reason=reason)
            patch.setattr(child_test, "Relay", partial(next, iter([relay])))
            between(request, said, (keeper, contract(registry)))
    assert len(drops) == len(PLACES) + 6 and min(drops.values()) >= 5, drops
