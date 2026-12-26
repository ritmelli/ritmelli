import asyncio
import gc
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
from ritmelli.ports.session import child_test, local_app, pace, relink
from ritmelli.ports.session.child_test import SKIP, STOP, Bench, between
from ritmelli.ports.session.cut import QUEUE_ITEMS
from ritmelli.ports.session.link_test import until
from ritmelli.ports.session.local_app import LocalApp
from ritmelli.ports.session.local_app_test import planted
from ritmelli.ports.session.relay_test import (
    AGAIN,
    FROM_SERVER,
    HELLO,
    LIMITS,
    SHARED,
    Relay,
    Socket,
)
from ritmelli.ports.session.relink_test import Time
from ritmelli.ports.session.states import STATES_PER_SECOND
from ritmelli.storage.effects import SaveSettings

type Ask = tuple[str, dict[str, Any], dict[str, Any]]
type Call = Callable[..., Awaitable[Any]]

BACK = ["linked", "lost", "linked"]
SEED = 4821
CLIENT = ClientWebSocketResponse


def test_a_link_that_takes_no_more_drops_and_leaves_only_the_caps_to_the_next_one(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    given, sends, sockets = planted(request), CLIENT.send_str, list[Any]()
    asks, never = [STOP | {"id": str(n)} for n in range(101)], asyncio.Event()

    async def full(socket: Any, text: str, compress: int | None = None) -> None:
        sockets.extend([] if socket in sockets else [socket])
        if socket is sockets[0] and json.loads(text)["type"] == "reply":
            await never.wait()
        await sends(socket, text, compress)

    async def said(bench: Bench) -> None:
        await bench.heard(3)
        given[1]["commands"].clear()
        assert bench.sent[0].transport is not None
        bench.sent[0].transport.close()
        messages = await bench.heard(5)
        await bench.ask(*asks)
        await bench.heard(8)
        link = ["hello", "caps", "state"]
        assert [each["type"] for each in messages] == [*link, *link[1:], *link]
        assert messages[1] != messages[3] == messages[6]
        await bench.ask(*asks[1:])
        await until(lambda: "100" in [each.get("id") for each in messages])
        bench.left.put_nowait("host_ended")
        assert (await bench.ended, bench.said) == ("host_ended", BACK)

    monkeypatch.setattr(local_app, "sleep", Time().sleep)
    monkeypatch.setattr(CLIENT, "send_str", full)
    between(request, said, given)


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
    """Where one link drops, by a close with a code or, for 0, a cut, and if the relay
    sees it. The answers of the app wait for a place, then for some turns of the loop,
    and come one per turn, from the first or from the last."""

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
    code = 0 if place == "hello" else code
    seen, side, turns = draw.random() < 0.5, draw.choice((0, -1)), draw.randrange(12)
    return Drop(place, code, seen, asks, held_until, side, turns)


class Dropping(Relay):
    """Drops each link as its plan says, and asks again what has no reply yet."""

    def __init__(self, plan: list[Drop], keeper: Keeper, ids: "count[int]") -> None:
        super().__init__()
        self.plan, self.here, self.ids = iter(plan), plan[0], ids
        self.keeper, self.linked, self.held_until, self.unsent = keeper, False, "", 0
        self.secret, self.opened = HELLO, 0
        self.pairs, self.said = list[tuple[object, object]](), list[str]()
        self.dues = {"early": NOT_OFFERED | {"type": "reply", "id": "early"}}
        self.waiting = dict[str, dict[str, Any]]()
        self.replies = defaultdict[str, list[dict[str, Any]]](list)
        self.posts, self.state = Counter[str](), dict[str, Any]()
        self.held, self.never = list[asyncio.Event](), asyncio.Event()
        self.left = asyncio.Queue[str]()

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
            self.held_until = ""
            self.freeing = asyncio.create_task(self.free())

    async def free(self) -> None:
        for _ in range(self.here.turns):
            await asyncio.sleep(0)
        while self.held and not self.held_until:
            self.held[self.here.side].set()
            await asyncio.sleep(0)

    def sending(self, sends: Call) -> Call:
        async def send(socket: Any, text: str, compress: int | None = None) -> None:
            """The send of what a link drops on goes out, and does not return. The link
            leaves the error of a send that nobody waits for any more."""
            task = asyncio.current_task()
            assert task is not None
            task.add_done_callback(lambda done: done.cancelled() or done.exception())
            kind = json.loads(text)["type"]
            if kind == "caps":
                self.pairs.append((self.said[-1:], ["lost"] * bool(self.said)))
            await sends(socket, text, compress)
            if kind in ("state", "reply") and self.here.place.startswith(kind):
                self.unsent += 1
                try:
                    await self.never.wait()
                finally:
                    self.unsent -= 1

        return send

    async def at(self, socket: Socket, place: str) -> None:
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

    async def ask(self, socket: Socket) -> None:
        for name, args, due in self.here.asks[: WAITING_AT_ONCE - len(self.waiting)]:
            alike = format(next(self.ids), "b").replace("0", "a").replace("1", "A")
            self.dues[alike] = {"type": "reply", "id": alike, **due}
            self.waiting[alike] = SKIP | {"id": alike, "name": name, "args": args}
        for each in [*self.waiting.values()]:
            await socket.send_json(each)

    async def heard(self, socket: Socket, /, *due: str) -> dict[str, Any]:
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
            self.opened += 1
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
        state = {"mix": {"volume": app[MixState].volume}}
        newest = {"type": "state", "rev": rev, "state": state}
        if self.state == newest and not self.waiting:
            await self.at(socket, "all")
        return message

    async def checked(self, bench: Bench, links: int, reason: str) -> None:
        self.left, self.said = bench.left, bench.said
        ended, _ = await asyncio.wait({bench.ended}, timeout=5)
        which = f"seed {SEED}, link {self.opened} of {links}: {self.here}"
        assert ended and bench.ended.result() == reason, which
        assert (self.opened, self.held) == (links, []), which
        if self.linked and isinstance(end := self.here.end, str) and end:
            assert self.messages[-1] == {"type": "end", "reason": end}, which
        for was, due in self.pairs:
            assert was == due, which
        assert self.said == [BACK[n % 2] for n in range(len(self.said))], which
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
    given = keeper, contract(registry)
    sends, posts = CLIENT.send_str, LocalApp.post
    for code, end, reason in ENDS:
        plan = planned(draw, code, end)
        for each in plan[:-1]:
            drops.update((each.place, f"seen {each.seen}", f"code {each.code}"))
        relay = Dropping(plan, keeper, ids)
        with monkeypatch.context() as patch:
            patch.setattr(gc, "collect", gc.collect if end == ENDS[-1][1] else Mock())
            patch.setattr(LocalApp, "post", relay.posting(posts))
            patch.setattr(CLIENT, "send_str", relay.sending(sends))
            said = partial(relay.checked, links=len(plan), reason=reason)
            patch.setattr(child_test, "Relay", partial(next, iter([relay])))
            between(request, said, given)
    assert len(drops) == len(PLACES) + 6 and min(drops.values()) >= 5, drops
