import asyncio
import json
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from ritmelli.kernel import Role
from ritmelli.kernel.command import Registry
from ritmelli.kernel.contract import contract
from ritmelli.kernel.keeper import Keeper
from ritmelli.kernel.keeper_test import Boom, PlayQueued, Set, kept, started
from ritmelli.testing_test import NEEDS, VOLUME, volume
from ritmelli.transports import screen
from ritmelli.transports.http_local import Online, RoleOf, app
from ritmelli.transports.screen import texts, ui_folder

type Client = TestClient[web.Request, web.Application]
type Talk[T] = Callable[[Client], Awaitable[T]]
type Planted = tuple[Keeper, dict[str, Any]]


def planted(
    request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Planted:
    package = f"planted_{tmp_path.name}"
    mix = volume(tmp_path, monkeypatch, package, VOLUME.replace("KEY", NEEDS))
    named = {"boom": Boom, "play_queued": PlayQueued, "set": Set, "volume": mix.Volume}
    registry = Registry(named, (), {})
    keeper = kept(registry, "storage", lambda _, __: None)
    return started(request, keeper), contract(registry)


def uncounted(_phone: str | None, /) -> Callable[[], None]:
    return lambda: None


def served[T](
    given: Planted, role_of: RoleOf, talk: Talk[T], online: Online = uncounted, /
) -> T:
    async def serve() -> T:
        hosts: set[str] = set()
        made = app(*given, role_of, hosts, online)
        async with TestClient(TestServer(made, host="127.0.0.1", port=0)) as client:
            hosts.add(f"{client.host}:{client.port}")
            return await talk(client)

    return asyncio.run(serve())


async def said(
    client: Client, method: str, path: str, /, **given: Any
) -> tuple[int, str]:
    async with client.request(method, path, **given) as response:
        return response.status, await response.text()


def pc(_: web.Request, /) -> Role:
    return Role.PC


def public(_: web.Request, /) -> Role:
    return Role.PUBLIC


def test_a_command_replies_with_its_rev_and_its_result_through_the_codec(
    request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def talk(client: Client) -> tuple[int, str]:
        return await said(client, "POST", "/api/command/set", json={"n": 1})

    status, text = served(planted(request, tmp_path, monkeypatch), pc, talk)
    assert (status, json.loads(text)) == (200, {"ok": True, "rev": 1, "data": {"n": 1}})


def test_each_refusal_comes_with_the_status_of_its_key(
    request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[tuple[str, dict[str, int] | None]] = [
        ("nope", {}),
        ("play_queued", {}),
        ("set", {"m": 1}),
        ("volume", {}),
        ("boom", None),
    ]

    async def talk(client: Client) -> list[tuple[int, str]]:
        return [
            await said(client, "POST", f"/api/command/{name}", json=args)
            for name, args in asked
        ]

    replies = served(planted(request, tmp_path, monkeypatch), pc, talk)
    keys = [(status, json.loads(text)["error"]["key"]) for status, text in replies]
    assert json.loads(replies[0][1]) == {
        "ok": False,
        "rev": 0,
        "error": {
            "key": "kernel.unknown_command",
            "params": {"name": "nope"},
            "text": "There is no command named nope.",
        },
    }
    assert keys == [
        (404, "kernel.unknown_command"),
        (501, "kernel.not_implemented"),
        (400, "kernel.bad_argument"),
        (409, "volume.needs_level_or_step"),
        (500, "kernel.defect"),
    ]


def test_a_body_that_is_not_a_json_object_is_refused_before_the_command_is_looked_up(
    request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def talk(client: Client) -> list[tuple[int, str]]:
        return [
            await said(client, "POST", "/api/command/nope", data=body)
            for body in ("[1]", "{")
        ]

    replies = served(planted(request, tmp_path, monkeypatch), pc, talk)
    keys = [(status, json.loads(text)["error"]["key"]) for status, text in replies]
    assert keys == [(400, "kernel.bad_body"), (400, "kernel.bad_body")]


def test_the_contract_is_served_from_memory(
    request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    given = planted(request, tmp_path, monkeypatch)

    async def talk(client: Client) -> tuple[int, str]:
        return await said(client, "GET", "/api/contract")

    status, text = served(given, pc, talk)
    assert (status, json.loads(text)) == (200, given[1])


def test_the_root_sends_to_the_page_which_comes_unstored_and_then_as_304(
    request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def talk(client: Client) -> list[object]:
        async with client.get("/", allow_redirects=False) as root:
            seen: list[object] = [root.status, root.headers.get("Cache-Control")]
            seen.append(root.headers["Location"])
        async with client.get("/t/ritmelli/") as page:
            tag = page.headers["ETag"]
            seen += [page.status, page.headers["Cache-Control"], await page.text()]
        async with client.get("/t/ritmelli/", headers={"If-None-Match": tag}) as again:
            seen += [again.status]
        return seen

    html = (ui_folder() / "index.html").read_text("utf-8")
    replies = served(planted(request, tmp_path, monkeypatch), pc, talk)
    assert replies[:3] == [302, None, "/t/ritmelli/"]
    assert replies[3:] == [200, "no-cache", html, 304]


def test_the_public_reads_the_page_src_and_texts_once_and_no_other_file_of_ui(
    request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = (
        "",
        "src/main.js",
        "package.json",
        "src/..%5Cpackage.json",
        "texts/es.json",
    )
    read: list[str] = []

    def counted(contract: dict[str, Any], ui: Path, lang: str, /) -> dict[str, str]:
        read.append(lang)
        return texts(contract, ui, lang)

    async def talk(client: Client) -> tuple[list[int], list[str]]:
        got = [(await said(client, "GET", f"/t/ritmelli/{each}"))[0] for each in paths]
        words: list[str] = []
        for lang in ("en", "pt", "pt"):
            async with client.get(f"/t/ritmelli/texts/{lang}.json") as replied:
                words.append((await replied.json())["volume.needs_level_or_step"])
        return got, words

    monkeypatch.setattr(screen, "texts", counted)
    got, words = served(planted(request, tmp_path, monkeypatch), public, talk)
    assert got == [200, 200, 404, 404, 404]
    assert words == ["Send a level or a step.", *["Mande um nível ou um passo."] * 2]
    assert read == ["en", "pt"]
