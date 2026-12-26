import asyncio
import json
import random
from collections.abc import Mapping
from itertools import product
from typing import Any

import pytest

import ritmelli.features
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import Role, State
from ritmelli.kernel.command import discover
from ritmelli.kernel.effect import EFFECT_PACKAGES, executors
from ritmelli.kernel.keeper import Keeper
from ritmelli.kernel.keeper_test import started
from ritmelli.ports.session.commands import Commands, Post
from ritmelli.transports.http_local import REQUEST_ID
from ritmelli.transports.http_local_test import Client, served

LETTER = "\u6b4c"
ALPHABETS = (f'aZ\u00e9{LETTER}\U0001f3b5\u0661"\\ \n\x1f', "x", "\u0661", " ")
SIZES = (0, 999, 1000, 1001, 1002, 1700)
NAMES = ("play_queued", "request", "skip")

type Said = Mapping[str, object]


class Link:
    """A session whose link takes each reply, and gives it to the one who asked."""

    def __init__(self, post: Post) -> None:
        self._said = asyncio.Queue[Said]()
        self._commands = Commands(post, self._said.put, lambda: -1, lambda _: True)
        self._commands.allow(NAMES)

    async def ask(self, id_: str, name: str) -> str:
        self._commands.take({"type": "command", "id": id_, "name": name, "args": {}})
        return json.dumps(await self._said.get())


def reply(id_: str, rev: int, body: Said) -> dict[str, object]:
    return {"type": "reply", "id": id_, "ok": "data" in body, "rev": rev, **body}


def failed(key: str, **params: str) -> dict[str, Any]:
    return {"error": {"key": f"queue.{key}", "params": params}}


def bodies(title: str, other: str) -> list[dict[str, Any]]:
    """What a reply shows of each form of answer of the app. The last ones have no text
    to cut."""
    return [
        {"data": {"ref": other, "title": title}},
        {"data": {"outcome": "queued", "title": title, "position": 1}},
        {"data": {"outcome": other, "title": None, "position": None}},
        failed("play_failed", title=title),
        failed("audio_missing", title=title),
        {"data": {"stopped": True}},
        {"data": {"duck": {"db": 6.0, "ms": 2000}}},
        failed("empty"),
    ]


def answered(said: dict[str, Any], detail: str) -> dict[str, Any]:
    """The app also gives a detail and a text, which the session never sees."""
    if said["ok"]:
        return said
    error = said["error"]
    hidden = {"params": {**error["params"], "detail": detail}, "text": detail}
    return {**said, "error": {**error, **hidden}}


def test_a_real_skip_to_a_huge_title_replies_with_its_first_letters(
    request: pytest.FixtureRequest,
) -> None:
    huge, long = LETTER * 175_000, LETTER * 150_000
    songs = {"mock:one": huge, "mock:refuse": huge, "mock:two": long}
    songs["youtube:three:broken"] = long
    items = tuple(Entry(ref, ref, title) for ref, title in songs.items())
    state = State().put(QueueState(items=items))
    registry = discover(ritmelli.features)
    keeper = Keeper(registry, executors("mock", EFFECT_PACKAGES), state)
    revs: list[int] = []

    async def talk(client: Client) -> list[list[str]]:
        async def post(name: str, args: Said, id_: str) -> Said:
            path, headers = f"/api/command/{name}", {REQUEST_ID: id_}
            async with client.post(path, json=args, headers=headers) as response:
                said = await response.json()
            revs.append(said["rev"])
            return said

        link = Link(post)
        return [[await link.ask(id_, "skip") for _ in range(2)] for id_ in "abcd"]

    said = served((started(request, keeper), {}), lambda _: Role.REMOTE, talk)
    shown = [
        {"data": {"ref": "mock:one", "title": LETTER * 1000}},
        failed("play_failed", title=LETTER * 1000),
        {"data": {"ref": "mock:two", "title": long}},
        failed("play_failed", title=long),
    ]
    due = [json.dumps(reply(*each)) for each in zip("abcd", revs, shown, strict=True)]
    right = [each == [text] * 2 for each, text in zip(said, due, strict=True)]
    assert right == [True] * 4


def test_only_a_reply_that_reaches_the_limit_is_cut_and_it_comes_again_equal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    draw = random.Random(6174)
    limit = "ritmelli.ports.session.commands.TEXT_MESSAGE_BYTES"
    answers: dict[str, dict[str, Any]] = {}
    wrong: list[tuple[int, int, int]] = []
    shorter: set[tuple[int, int]] = set()

    async def post(_name: str, _args: Said, id_: str) -> Said:
        return answers[id_]

    def drawn() -> tuple[str, str]:
        letters = draw.choices(draw.choice(ALPHABETS), k=draw.choice(SIZES))
        return "".join(letters), "".join(letters[:1000])

    async def ask_each() -> None:
        link = Link(post)
        for n, kind, at in product(range(12), range(8), range(5)):
            id_ = f"{n}_{kind}_{at}".ljust(draw.randint(1, 64), "-")
            rev, name = draw.choice((0, 7, 12_345)), draw.choice(NAMES)
            texts = zip(drawn(), drawn(), strict=True)
            whole, cut = (reply(id_, rev, bodies(*each)[kind]) for each in texts)
            answers[id_] = answered(whole, "x" * draw.choice((0, 5000)))
            size = len(json.dumps(whole))
            limits = (size * 4, size + 1, size, size - 1, size // 4)
            with monkeypatch.context() as patched:
                patched.setattr(limit, limits[at])
                first = await link.ask(id_, name)
            due = json.dumps(whole if at < 2 else cut)
            if [first, await link.ask(id_, name)] != [due] * 2:
                wrong.append((n, kind, at))
            if whole != cut:
                shorter.add((kind, at))

    asyncio.run(ask_each())
    assert wrong == []
    assert shorter == set(product(range(5), range(5)))
