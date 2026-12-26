import asyncio
import json
import random
from collections.abc import Mapping
from itertools import cycle, islice, product
from typing import Any

import pytest

import ritmelli.features
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import Role, State
from ritmelli.kernel.command import discover
from ritmelli.kernel.effect import EFFECT_PACKAGES, executors
from ritmelli.kernel.keeper import Keeper
from ritmelli.kernel.keeper_test import started
from ritmelli.ports.session.commands import REPLIES_KEPT, Commands, Post
from ritmelli.ports.session.commands_test import error, reply
from ritmelli.ports.session.cut import CUT_TEXT_LETTERS, TEXT_MESSAGE_BYTES
from ritmelli.ports.session.cut_test import LETTER
from ritmelli.transports.http_local import REQUEST_ID
from ritmelli.transports.http_local_test import Client, served

MIXED = f'aZ\u00e9e\u0301\uff21{LETTER}\U0001f3b5\u0661"\\ \n\x1f'
ALPHABETS = (MIXED, "x", "\u0661", " ", "a&<\t\ud83c")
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


def once(answers: dict[str, dict[str, Any]]) -> Post:
    """An app that has one answer for each id. A refusal has a text and a detail too,
    which the session never sees."""

    async def post(_name: str, _args: Said, id_: str) -> Said:
        said = answers.pop(id_)
        if said["ok"]:
            return said
        refusal, hidden = said["error"], "x" * 5000
        params = {**refusal["params"], "detail": hidden}
        return {**said, "error": {**refusal, "params": params, "text": hidden}}

    return post


def asked(outcome: str, title: str | None, place: int | None) -> dict[str, Any]:
    return {"data": {"outcome": outcome, "title": title, "position": place}}


def bodies(title: str, other: str) -> list[dict[str, Any]]:
    """What a reply shows of each answer of the app that has a title, and of four that
    have none."""
    places = 1 + len(title[:6]), 1, 12, 1_234, 12_345
    waiting = product(("queued", "already_queued"), places)
    return [
        {"data": {"ref": other, "title": title}},
        *(asked(outcome, title, at) for outcome, at in waiting),
        asked("playing_now", title, None),
        asked("already_playing", title, None),
        asked(other, None, None),
        error("queue.play_failed", title=title),
        error("queue.audio_missing", title=title),
        {"data": {"stopped": True}},
        {"data": {"duck": {"db": 6.0, "ms": 2000}}},
        error("queue.empty"),
    ]


FORMS = range(len(bodies("", "")))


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
        error("queue.play_failed", title=LETTER * FIRST),
        {"data": {"ref": "mock:two", "title": long}},
        error("queue.play_failed", title=longest),
    ]
    due = [json.dumps(reply(*each)) for each in zip("abcd", revs, shown, strict=True)]
    assert [each == due for each in said] == [True] * 2


def test_only_a_reply_that_reaches_the_limit_is_cut_and_it_comes_again_equal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    draw = random.Random(6174)
    limit = "ritmelli.ports.session.commands.TEXT_MESSAGE_BYTES"
    most = int(REPLIES_KEPT)
    wrong: list[tuple[int, int]] = []

    def drawn() -> tuple[str, str]:
        letters = draw.choices(draw.choice(ALPHABETS), k=draw.choice(SIZES))
        return "".join(letters), "".join(letters[:FIRST])

    async def ask_each(asks: int) -> bool:
        answers: dict[str, dict[str, Any]] = {}
        dues: dict[str, str] = {}
        link = Link(once(answers))
        around = cycle(product(FORMS, range(5)))
        for n, (kind, at) in enumerate(islice(around, asks)):
            start, end = ("Mm", "", "-", "_")[n % 4], "-_"[n // 4 % 2]
            id_ = f"{start}{n}_{kind}_{at}".ljust(draw.randint(1, 64), end)
            rev, name = draw.choice((0, 7, 12_345, 1_234_567)), draw.choice(NAMES)
            texts = zip(drawn(), drawn(), strict=True)
            whole, cut = (reply(id_, rev, bodies(*each)[kind]) for each in texts)
            answers[id_], said = whole, json.dumps(whole)
            size = len(said)
            limits = (size + 1, size * 4, size, size // 4, size - 1)
            with monkeypatch.context() as patched:
                patched.setattr(limit, limits[at])
                first = await link.ask(id_, name)
            due = dues[id_] = json.dumps(cut) if at > 1 else said
            got = first, await link.ask(id_, name), json.dumps(whole)
            if got != (due, due, said):
                wrong.append((kind, at))
        kept = list(dues.items())[-most:]
        return [(id_, await link.ask(id_, "skip")) for id_, _ in kept] == kept

    assert [asyncio.run(ask_each(asks)) for asks in (most, most * 3 // 2)] == [True] * 2
    assert wrong == []


def test_a_title_is_cut_from_the_real_limit_on_and_stays_whole_below_it(
    recorded: list[dict[str, Any]],
) -> None:
    limit = int(TEXT_MESSAGE_BYTES)
    below = (10_000, 100_000, 500_000, 900_100, 1_000_000, limit - 1)
    sizes = (*below, limit, limit + 1, 1_050_100, limit * 3 // 2, limit * 6)
    wrong: list[tuple[int, int]] = []

    async def ask_each() -> None:
        answers: dict[str, dict[str, Any]] = {}
        link = Link(once(answers))
        for size, kind in product(sizes, FORMS):
            id_ = f"{kind}-{size}"
            bare = reply(id_, 7, bodies("", "mock:one")[kind])
            title = "x" * (size - len(json.dumps(bare)))
            texts = title, title if size in below else title[:FIRST]
            answers[id_], due = (
                reply(id_, 7, bodies(each, "mock:one")[kind]) for each in texts
            )
            if [await link.ask(id_, "skip") for _ in range(2)] != [json.dumps(due)] * 2:
                wrong.append((size, kind))

    asyncio.run(ask_each())
    assert (wrong, recorded) == ([], [])
