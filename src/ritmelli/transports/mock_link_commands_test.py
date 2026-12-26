import asyncio
import json
from typing import Any

import pytest
from aiohttp import ClientWebSocketResponse as Page

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.mix.state import MixState
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Role, State
from ritmelli.kernel.codec import Json, encode
from ritmelli.kernel.keeper import Keeper, Reply
from ritmelli.transports.http_local_test import Client
from ritmelli.transports.mock_link_test import (
    NINE,
    Linked,
    a_pass,
    closed,
    heard,
    hello,
    hop,
    opened,
)
from ritmelli.transports.mock_link_test import linked as linked

TWO = "mock:two:handover"
PLAYING = PlaybackState(Track("mock:one", "One"), "playing", anchor=Anchor(0, 0.0))
SONGS = (("mock:five", "Five"), (TWO, "Two"), ("mock:three", "Three"))
BACK = {"type": "status", "is": "on"}
ITEMS = tuple(Entry(f"q{n}", *song) for n, song in enumerate(SONGS))
STATE = (
    State()
    .put(PLAYING)
    .put(QueueState(ITEMS))
    .put(MixState(volume=0.3))
    .put(TransitionState(stage="due"))
    .put(AutoplayState(on=False))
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


async def asked(page: Page, name: str, asks: str) -> Any:
    await ask(page, name, asks)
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
        reply = await asked(one, "skip", "7")
        rev = (await deck(two, "mock:three", "playing", 0.0))["rev"]
        data = {"ref": "mock:three", "title": "Three"}
        said = {"type": "reply", "id": "7", "ok": True, "rev": rev, "data": data}
        assert reply == said
        await ask(two, "request", "", text="four")
        await ask(two, "pause", " \u00e9\n")
        both = [await replied(two), await replied(two)]
        data = {"outcome": "playing_now", "title": "Four", "position": None}
        said = {"": data, " \u00e9\n": None}
        assert {each["id"]: each["data"] for each in both} == said
        replies = [await asked(two, name, name) for name in NINE]
        errors = {each["id"]: each["error"] for each in replies if not each["ok"]}
        given = {name: (await pc(keeper, name)).error for name in NINE[4:]}
        assert errors == json.loads(encode(given))

    linked(talk, STATE)


def test_the_age_starts_again_when_only_the_track_the_status_or_the_anchor_changes(
    linked: Linked, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def talk(http: Client, keeper: Keeper) -> None:
        page = await greeted(http)
        await ask(page, "remove", "1", qid="q0")
        new = [await deck(page, TWO, "playing", 0.0)]
        hop(monkeypatch, 30)
        await ask(page, "pause", "2")
        new.append(await deck(page, TWO, "paused", 0.0))
        hop(monkeypatch, 30)
        await pc(keeper, "seek", seconds=9.0)
        new.append(await deck(page, TWO, "paused", 9.0))
        await ask(page, "skip", "3")
        new.append(await deck(page, "mock:three", "playing", 0.0))
        hop(monkeypatch, 30)
        await pc(keeper, "save", query="three")
        pages = (page, await greeted(http))
        old = [await deck(each, "shelf:three", "playing", 0.0) for each in pages]
        await far(http, "away")
        await pc(keeper, "stop")
        hop(monkeypatch, 30)
        await far(http, "back")
        old.append(await deck(page, None, "idle", None))
        assert [each["age"] < 1 for each in new] == [True] * 4
        assert [30 <= each["age"] < 40 for each in old] == [True] * 3

    linked(talk, STATE)


def test_away_and_leave_stop_the_state_and_refuse_a_command_until_back(
    linked: Linked,
) -> None:
    async def talk(http: Client, keeper: Keeper) -> None:
        page = await greeted(http)
        await deck(page, "mock:one", "playing", 0.0)
        for name, status, level in (
            ("away", "host_away", 0.4),
            ("leave", "no_session", 0.5),
        ):
            for _ in range(2):
                await far(http, name)
            await pc(keeper, "volume", level=level)
            late = await greeted(http)
            assert (await heard(late))[0]["type"] == "caps"
            await ask(page, "skip", "1")
            await ask(page, "play", "2")
            for each in (page, late):
                assert await heard(each) == [{"type": "status", "is": status}]
            no = [refused("1", status, -1), refused("2", "not_allowed", -1)]
            assert await heard(page, 2) == no
            await far(http, "back")
            on, now = await heard(page, 2)
            assert (on, now["state"]["mix"]) == (BACK, {"volume": level})
            assert await heard(late, 2) == [on, now]
            await ask(page, "duck", "3")
            assert await heard(page) == [refused("3", "not_allowed", now["rev"])]
        for name in ("leave", "away", "leave", "back"):
            await far(http, name)
        said = [each.get("is") for each in await heard(page, 5)]
        assert said == ["no_session", "host_away", "no_session", "on", None]

    linked(talk, STATE)


def test_drop_closes_every_page_and_a_new_one_hears_each_beat_in_time(
    linked: Linked, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def talk(http: Client, keeper: Keeper) -> None:
        silent, page = await opened(http), await greeted(http)
        await heard(page, 3)
        await far(http, "drop")
        assert [await closed(each) for each in (silent, page)] == [1001, 1001]
        page = await greeted(http)
        await heard(page, 3)
        await pc(keeper, "volume", level=0.9)
        assert (await heard(page))[0]["state"]["mix"] == {"volume": 0.9}
        for seconds, kinds in ((15, ["reply"]), (5.5, ["beat", "reply"])) * 2:
            hop(monkeypatch, seconds)
            for _ in range(5):
                await asyncio.sleep(0)
            await ask(page, "play", "1")
            assert [each["type"] for each in await heard(page, len(kinds))] == kinds

    linked(talk, STATE)


def test_a_command_with_a_field_that_is_wrong_missing_or_too_long_closes_its_page(
    linked: Linked,
) -> None:
    async def talk(http: Client, _keeper: Keeper) -> None:
        good = '{"type": "command", "id": "1", "name": "skip", "args": {}}'
        for old, new in (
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
