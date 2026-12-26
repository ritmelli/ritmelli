import asyncio
from concurrent.futures import Future
from typing import Any

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import BaseTestServer, RawTestServer

from ritmelli.kernel import Role, State
from ritmelli.kernel.command import Registry
from ritmelli.kernel.contract import contract
from ritmelli.kernel.keeper import Keeper, Reply
from ritmelli.kernel.keeper_test import Count, started
from ritmelli.kernel.remote_test import Bump
from ritmelli.ports.session import local_app
from ritmelli.ports.session.local_app import LocalApp
from ritmelli.transports.http_local import REMOTE, REQUEST_ID
from ritmelli.transports.http_local_test import Client, Planted, served

TOKEN = "token-example"
Told = asyncio.Queue[tuple[str, str]]


def planted(request: pytest.FixtureRequest) -> Planted:
    registry = Registry({"skip": Bump}, (Count,), {})
    keeper = started(request, Keeper(registry, {}, State().put(Count())))
    return keeper, contract(registry)


def by_token(request: web.Request, /) -> Role:
    return Role.REMOTE if request.headers.get(REMOTE) == TOKEN else Role.PC


def linked(server: Client | BaseTestServer, /) -> tuple[LocalApp, Told]:
    port, told = server.make_url("/").port, Told()
    assert port is not None
    app = LocalApp(port, TOKEN, lambda event, raw: told.put_nowait((event, raw)))
    return app, told


@pytest.mark.parametrize(
    ("others", "losses", "tries"), [(31, 1, 2), (31, 2, 2), (32, 1, 1), (64, 1, 1)]
)
def test_a_lost_skip_goes_once_more_while_the_app_knows_its_id_and_skips_once(
    request: pytest.FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
    others: int,
    losses: int,
    tries: int,
) -> None:
    given = planted(request)
    keeper, submit = given[0], given[0].submit
    asked: list[web.Request] = []
    held: Future[Reply] = Future()
    lost = [held] * losses

    def role_of(sent: web.Request, /) -> Role:
        asked.append(sent)
        return by_token(sent)

    def lossy(*call: Any) -> Future[Reply]:
        reply = submit(*call)
        reply.result(1)
        return lost.pop() if lost and call[3] == "skip" else reply

    async def talk(client: Client) -> object:
        app, _ = linked(client)
        skip = asyncio.create_task(app.post("skip", {}, "skip"))
        while len(lost) == losses and not skip.done():
            await asyncio.sleep(0)
        for n in range(others):
            await app.post("skip", {}, str(n))
        held.cancel()
        [ended] = await asyncio.gather(skip, return_exceptions=True)
        await app.close()
        return ended

    monkeypatch.setattr(keeper, "submit", lossy)
    ended = served(given, role_of, talk)
    if losses < tries:
        assert ended == {"ok": True, "rev": 1, "data": {"n": 1}}
    else:
        assert isinstance(ended, aiohttp.ClientConnectionError)
    ids = [each.headers[REQUEST_ID] for each in asked]
    assert ids == ["skip", *map(str, range(others)), *["skip"] * (tries - 1)]
    assert {each.headers[REMOTE] for each in asked} == {TOKEN}
    assert keeper.snapshot().state[Count] == Count(others + 1)


def test_an_answer_with_no_json_fails_at_once_with_no_token_in_its_error() -> None:
    asked: list[tuple[str, object]] = []

    async def broken(request: web.BaseRequest) -> web.Response:
        asked.append((request.path, await request.json()))
        return web.Response(status=500, text="broken")

    async def talk() -> BaseException:
        async with RawTestServer(broken) as server:
            app, _ = linked(server)
            with pytest.raises(RuntimeError) as failed:
                await app.post("skip", {"by": 2}, "one")
            await app.close()
        return failed.value

    error = asyncio.run(talk())
    assert str(error) == "the app answered skip with no JSON (status 500)"
    assert error.__context__ is None
    assert asked == [("/api/command/skip", {"by": 2})]


def test_a_redirect_takes_the_token_to_no_other_address(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[str] = []
    asleep = asyncio.Event()

    async def away(request: web.BaseRequest) -> web.Response:
        asked.append(request.path)
        raise web.HTTPTemporaryRedirect("/elsewhere")

    async def until_closed(_: float) -> None:
        asleep.set()
        await asyncio.Event().wait()

    async def talk() -> None:
        async with RawTestServer(away) as server:
            app, _ = linked(server)
            with pytest.raises(RuntimeError, match="status 307"):
                await app.post("skip", {}, "one")
            following = asyncio.create_task(app.follow())
            await asleep.wait()
            await app.close()
            await following

    monkeypatch.setattr(local_app, "sleep", until_closed)
    asyncio.run(talk())
    assert asked == ["/api/command/skip", "/api/events"]
