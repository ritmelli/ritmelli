import asyncio
import json
from concurrent.futures import Future
from typing import Any

import pytest
from aiohttp import ClientWebSocketResponse as Page

from ritmelli.features.mix.state import MixState
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Role, State
from ritmelli.kernel.codec import Json, decode, encode
from ritmelli.kernel.keeper import Keeper, Reply
from ritmelli.transports.http_local_test import Client
from ritmelli.transports.mock_link_test import (
    LONG,
    NINE,
    Linked,
    a_pass,
    closed,
    frozen,
    heard,
    hello,
    hop,
    opened,
)
from ritmelli.transports.mock_link_test import linked as linked

TWO = "mock:two:handover"
ONE = Track("mock:two:one:handover", "Two")
SONGS = (("mock:five", "Five"), (TWO, "Two"), ("mock:three", "Three"))
BACK = {"type": "status", "is": "on"}
ITEMS = tuple(Entry(f"q{n}", *song) for n, song in enumerate(SONGS))
STATE = (
    State()
    .put(PlaybackState(ONE, "playing", anchor=Anchor(0, 0.0)))
    .put(QueueState(ITEMS))
    .put(MixState(volume=0.3))
    .put(TransitionState(stage="due"))
)


def refused(asks: str, why: str, rev: int) -> Json:
    key = f"link.{why}"
    error: Json = {"key": key, "params": {"detail": "no answer"}, "text": key}
    return {"type": "reply", "id": asks, "ok": False, "rev": rev, "error": error}


async def pc(keeper: Keeper, name: str, **args: Json) -> Reply:
    return await asyncio.wrap_future(keeper.submit(name, args, Role.PC, ""))


async def far(http: Client, name: str) -> None:
    async with http.post(f"/link/api/command/{name}") as reply:
        assert reply.ok


async def greeted(http: Client) -> Page:
    return await opened(http, hello(await a_pass(http)))


async def ask(page: Page, name: str, asks: str, **args: Json) -> None:
    await page.send_json({"type": "command", "id": asks, "name": name, "args": args})


async def replied(page: Page) -> Any:
    while (reply := (await heard(page))[0])["type"] != "reply":
        pass
    return reply


async def asked(page: Page, name: str, asks: str, **args: Json) -> Any:
    await ask(page, name, asks, **args)
    reply = await replied(page)
    assert reply["id"] == asks
    return reply


async def deck(page: Page, *wanted: object) -> Any:
    while True:
        if (said := (await heard(page))[0])["type"] == "state":
            track, status, anchor = said["state"]["playback"].values()
            if (track and track["ref"], status, anchor and anchor["seconds"]) == wanted:
                return said


def test_two_pages_with_one_id_skip_twice_and_each_hears_only_its_own_reply(
    linked: Linked,
) -> None:
    async def talk(http: Client, keeper: Keeper) -> None:
        one, two = await greeted(http), await greeted(http)
        assert (await asked(one, "skip", "1"))["data"]["title"] == "Five"
        assert (await asked(two, "skip", "1"))["data"]["title"] == "Two"
        got = await asked(one, "skip", "7")
        rev = (await deck(two, "mock:three", "playing", 0.0))["rev"]
        data = {"ref": "mock:three", "title": "Three"}
        assert got == {"type": "reply", "id": "7", "ok": True, "rev": rev, "data": data}
        await ask(two, "request", "", text="four")
        await ask(two, "pause", " \u00e9\n")
        await ask(two, "volume", "Aa" * 40, level=0)
        three = [await replied(two) for _ in range(3)]
        data = {"outcome": "playing_now", "title": "Four", "position": None}
        said = {"": data, " \u00e9\n": None, "Aa" * 40: {"level": 0}}
        assert {each["id"]: each["data"] for each in three} == said
        nine = {name: await asked(two, name, "1") for name in NINE}
        errors = {name: each["error"] for name, each in nine.items() if not each["ok"]}
        given = {name: (await pc(keeper, name)).error for name in NINE[4:]}
        assert errors == json.loads(encode(given))
        odd = " \u00e9B " * 30
        for args in ({"mode": odd}, {odd: 1}):
            why = (await pc(keeper, "request", text="four", **args)).error
            got = await asked(two, "request", "1", text="four", **args)
            assert got["error"] == json.loads(encode(why))

    linked(talk, STATE)


def test_the_age_starts_again_when_only_the_track_the_status_or_the_anchor_changes(
    linked: Linked, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def talk(http: Client, keeper: Keeper) -> None:
        page = await greeted(http)
        await ask(page, "remove", "1", qid="q0")
        new = [await deck(page, TWO, "playing", 0.0)]
        hop(monkeypatch, 30.4)
        await ask(page, "pause", "2")
        new.append(await deck(page, TWO, "paused", 0.0))
        hop(monkeypatch, 30.4)
        await pc(keeper, "seek", seconds=0.9)
        new.append(await deck(page, TWO, "paused", 0.9))
        await ask(page, "skip", "3")
        new.append(await deck(page, "mock:three", "playing", 0.0))
        hop(monkeypatch, 30.4)
        await pc(keeper, "save", query="three")
        old = [await deck(page, "shelf:three", "playing", 0.0)]
        await asked(page, "request", "4", text="four", mode="queue")
        old.append(await deck(await greeted(http), "shelf:three", "playing", 0.0))
        await far(http, "away")
        await pc(keeper, "stop")
        hop(monkeypatch, 30.4)
        await far(http, "back")
        old.append(await deck(page, None, "idle", None))
        assert [each["age"] < 1 for each in new] == [True] * 4
        assert [30 < each["age"] < 40 for each in old] == [True] * 3

    linked(talk, STATE)


def test_away_and_leave_stop_the_state_not_the_beat_and_refuse_a_command_until_back(
    linked: Linked, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def talk(http: Client, keeper: Keeper) -> None:
        page = await greeted(http)
        await heard(page, 3)
        for name, gone, to in (("away", "host_away", 1), ("leave", "no_session", 0)):
            for _ in range(2):
                await far(http, name)
            await pc(keeper, "volume", level=to)
            late = await greeted(http)
            assert (await heard(late))[0]["type"] == "caps"
            await ask(page, "skip", "1")
            await ask(page, "play", "2")
            for each in (page, late):
                assert await heard(each) == [{"type": "status", "is": gone}]
            no = [refused("1", gone, -1), refused("2", "not_allowed", -1)]
            assert await heard(page, 2) == no
            hop(monkeypatch, 20.4)
            for each in (page, late):
                assert await heard(each) == [{"type": "beat"}]
            await far(http, "back")
            on, now = await heard(page, 2)
            assert (on, now["state"]["mix"]) == (BACK, {"volume": to})
            assert await heard(late, 2) == [on, now]
            await far(http, "back")
            await ask(page, "duck", "3")
            assert await heard(page) == [refused("3", "not_allowed", now["rev"])]
            await asked(page, "duck", " aB " * 9)
        held = Future[None]()
        keeper.subscribe(lambda _: held.result(5))
        gone = await greeted(http)
        await ask(gone, "volume", "4", level=0.6)
        assert (await heard(page))[0]["state"]["mix"] == {"volume": 0.6}
        await gone.close()
        await ask(page, "volume", "4", level=0.6)
        await asked(page, "play", "5")
        for name in ("leave", "away", "leave"):
            await far(http, name)
        held.set_result(None)
        said = [each.get("is", each.get("id")) for each in await heard(page, 4)]
        assert said == ["no_session", "host_away", "no_session", "4"]
        hop(monkeypatch, 4000)
        assert (await heard(late, 204))[4:] == [{"type": "beat"}] * 200

    linked(talk, STATE)


def test_each_beat_comes_in_time_and_drop_closes_every_page_and_keeps_the_age(
    linked: Linked, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def talk(http: Client, keeper: Keeper) -> None:
        now = asyncio.get_running_loop().time()
        await frozen(http, keeper, 1)
        monkeypatch.setattr(asyncio.get_running_loop(), "time", lambda: now)
        page = await greeted(http)
        rev = (await heard(page, 3))[2]["rev"]
        no = refused("1", "not_allowed", rev)
        for seconds, beats in ((19.9, 0), (5, 1), (15, 0), (0.2, 1)):
            hop(monkeypatch, seconds)
            await ask(page, "play", "1")
            assert await heard(page, beats + 1) == [{"type": "beat"}] * beats + [no]
        silent = await opened(http)
        dropped = asyncio.create_task(far(http, "drop"))
        assert [await closed(each) for each in (silent, page)] == [1001, 1001]
        page = await greeted(http)
        assert (await heard(page, 3))[1] == BACK
        hop(monkeypatch, 0.6)
        await dropped
        assert await asked(page, "play", "1") == no
        await page.close()
        await far(http, "leave")
        await pc(keeper, "stop")
        hop(monkeypatch, 30.4)
        for name in ("away", "leave"):
            await far(http, name)
            page = await greeted(http)
            await heard(page, 2)
            await far(http, "drop")
            assert await closed(page) == 1001
        page = await greeted(http)
        assert (await heard(page, 2))[1]["is"] == "no_session"
        await far(http, "back")
        assert (await heard(page, 2))[1]["age"] == pytest.approx(30.4)
        hop(monkeypatch, 60)
        assert (await heard(await greeted(http), 3))[2]["age"] == pytest.approx(90.4)

    linked(talk, STATE.put(decode(QueueState, LONG)))


def test_a_command_with_a_field_that_is_wrong_missing_or_too_long_closes_its_page(
    linked: Linked,
) -> None:
    async def talk(http: Client, _keeper: Keeper) -> None:
        good = '{"type": "command", "id": "1", "name": "skip", "args": {}}'
        for old, new in (
            ('"command"', '"later"'),
            ('"1"', "1"),
            ('"skip"', "null"),
            ("{}", "[]"),
            (', "args": {}', ""),
            ("{}", '{"text": "%s"}' % ("x" * 4096)),
            (good, "skip"),
        ):
            page = await greeted(http)
            await heard(page, 3)
            await page.send_str(good.replace(old, new))
            assert await closed(page) == 4400, new[:99]

    linked(talk, STATE)
