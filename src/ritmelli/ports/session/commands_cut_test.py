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
from ritmelli.ports.session.cut import CUT_TEXT_LETTERS, TEXT_MESSAGE_BYTES
from ritmelli.ports.session.cut_test import LETTER
from ritmelli.transports.http_local import REQUEST_ID
from ritmelli.transports.http_local_test import Client, served

MIXED = f'aZ\u00e9e\u0301\uff21{LETTER}\U0001f3b5\u0661"\\ \n\x1f'
ALPHABETS = (MIXED, "x", "\u0661", " ")
LETTERS_THAT_FIT = int(TEXT_MESSAGE_BYTES) // len(r"\u6b4c")
FIRST = int(CUT_TEXT_LETTERS)
SIZES = (0, FIRST - 1, FIRST, FIRST + 1, FIRST + 2, FIRST + 700)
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


def asked(outcome: str, title: str | None, place: int | None) -> dict[str, Any]:
    return {"data": {"outcome": outcome, "title": title, "position": place}}


def bodies(title: str, other: str) -> list[dict[str, Any]]:
    """What a reply shows of each answer of the app that has a title, and of four that
    have none."""
    return [
        {"data": {"ref": other, "title": title}},
        asked("queued", title, 1 + len(title[:6])),
        asked("already_queued", title, 1_234),
        asked("playing_now", title, None),
        asked("already_playing", title, None),
        asked(other, None, None),
        failed("play_failed", title=title),
        failed("audio_missing", title=title),
        {"data": {"stopped": True}},
        {"data": {"duck": {"db": 6.0, "ms": 2000}}},
        failed("empty"),
    ]


def test_a_real_skip_to_a_huge_title_replies_with_its_first_letters(
    request: pytest.FixtureRequest,
) -> None:
    long, longest = LETTER * 150_000, LETTER * (LETTERS_THAT_FIT - 25)
    songs = {
        "mock:one": LETTER * 175_000,
        "mock:refuse": LETTER * LETTERS_THAT_FIT,
        "mock:two": long,
        "youtube:three:broken": longest,
    }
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
        return [[await link.ask(id_, "skip") for id_ in "abcd"] for _ in range(2)]

    said = served((started(request, keeper), {}), lambda _: Role.REMOTE, talk)
    shown = [
        {"data": {"ref": "mock:one", "title": LETTER * FIRST}},
        failed("play_failed", title=LETTER * FIRST),
        {"data": {"ref": "mock:two", "title": long}},
        failed("play_failed", title=longest),
    ]
    due = [json.dumps(reply(*each)) for each in zip("abcd", revs, shown, strict=True)]
    assert [each == due for each in said] == [True] * 2


def test_only_a_reply_that_reaches_the_limit_is_cut_and_it_comes_again_equal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    draw = random.Random(6174)
    limit = "ritmelli.ports.session.commands.TEXT_MESSAGE_BYTES"
    answers: dict[str, dict[str, Any]] = {}
    wrong: list[tuple[int, int, int]] = []

    async def post(_name: str, _args: Said, id_: str) -> Said:
        return answers[id_]

    def drawn() -> tuple[str, str]:
        letters = draw.choices(draw.choice(ALPHABETS), k=draw.choice(SIZES))
        return "".join(letters), "".join(letters[:FIRST])

    async def ask_each() -> None:
        link = Link(post)
        for n, kind, at in product(range(12), range(11), range(3)):
            id_ = f"Mm{n}_{kind}_{at}".ljust(draw.randint(1, 64), "-")
            rev, name = draw.choice((0, 7, 12_345)), draw.choice(NAMES)
            texts = zip(drawn(), drawn(), strict=True)
            whole, cut = (reply(id_, rev, bodies(*each)[kind]) for each in texts)
            answers[id_] = whole
            size = len(json.dumps(whole))
            with monkeypatch.context() as patched:
                patched.setattr(limit, (size + 1, size, size // 4)[at])
                first = await link.ask(id_, name)
            due = json.dumps(cut if at else whole)
            if [first, await link.ask(id_, name)] != [due] * 2:
                wrong.append((n, kind, at))

    asyncio.run(ask_each())
    assert wrong == []
