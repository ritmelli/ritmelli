import asyncio
from concurrent.futures import Future
from dataclasses import dataclass
from typing import Any

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import BaseTestServer, RawTestServer

from ritmelli.kernel import Command, Outcome, Role, State, command
from ritmelli.kernel.command import Registry
from ritmelli.kernel.command_test import Done
from ritmelli.kernel.contract import contract
from ritmelli.kernel.keeper import Keeper, Reply
from ritmelli.kernel.keeper_test import Count, started
from ritmelli.ports.session import local_app
from ritmelli.ports.session.local_app import LocalApp
from ritmelli.transports.http_local import REMOTE, REQUEST_ID
from ritmelli.transports.http_local_test import Client, Planted, served

TOKEN = "token-example"
Told = asyncio.Queue[tuple[str, str]]


@command(roles={Role.REMOTE}, example={"by": 1})
@dataclass(frozen=True)
class Skip(Command):
    by: int

    def apply(self, state: State, /) -> Outcome[Done]:
        skipped = Count(state[Count].n + self.by)
        return Outcome(state.put(skipped), result=Done(skipped.n))


def planted(request: pytest.FixtureRequest) -> Planted:
    registry = Registry({"skip": Skip}, (Count,), {})
    keeper = started(request, Keeper(registry, {}, State().put(Count())))
    return keeper, contract(registry)


def by_token(request: web.Request, /) -> Role:
    return Role.REMOTE if request.headers.get(REMOTE) == TOKEN else Role.PC


def linked(server: Client | BaseTestServer, /) -> tuple[LocalApp, Told]:
    port, told = server.make_url("/").port, Told()
    assert port is not None
    app = LocalApp(port, TOKEN, lambda event, raw: told.put_nowait((event, raw)))
    return app, told


def test_a_skip_whose_reply_is_lost_goes_once_more_with_its_id_and_skips_once(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    given = planted(request)
    keeper, submit = given[0], given[0].submit
    asked: list[web.Request] = []
    lost = [True, False, True, True]

    def role_of(sent: web.Request, /) -> Role:
        asked.append(sent)
        return by_token(sent)

    def lossy(*call: Any) -> Future[Reply]:
        reply = submit(*call)
        reply.result(1)
        if lost.pop(0) and (transport := asked[-1].transport):
            transport.close()
        return reply

    async def talk(client: Client) -> dict[str, object]:
        app, _ = linked(client)
        reply = await app.post("skip", {"by": 2}, "one")
        with pytest.raises(aiohttp.ClientConnectionError):
            await app.post("skip", {"by": 3}, "two")
        await app.close()
        return reply

    monkeypatch.setattr(keeper, "submit", lossy)
    assert served(given, role_of, talk) == {"ok": True, "rev": 1, "data": {"n": 2}}
    assert [each.headers[REQUEST_ID] for each in asked] == ["one", "one", "two", "two"]
    assert [each.headers[REMOTE] for each in asked] == [TOKEN] * 4
    assert keeper.snapshot().state[Count] == Count(5)


def test_an_answer_with_no_json_fails_at_once_with_no_token_in_its_error() -> None:
    asked: list[str] = []

    async def broken(request: web.BaseRequest) -> web.Response:
        asked.append(request.path)
        return web.Response(status=500, text="broken")

    async def talk() -> BaseException:
        async with RawTestServer(broken) as server:
            app, _ = linked(server)
            with pytest.raises(RuntimeError) as failed:
                await app.post("skip", {}, "one")
            await app.close()
        return failed.value

    error = asyncio.run(talk())
    assert str(error) == "the app answered skip with no JSON (status 500)"
    assert error.__context__ is None
    assert asked == ["/api/command/skip"]


def test_a_redirect_takes_the_token_to_no_other_address(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reached: list[str] = []
    asleep = asyncio.Event()

    async def elsewhere(request: web.BaseRequest) -> web.Response:
        reached.append(request.path)
        return web.json_response({})

    async def until_closed(_: float) -> None:
        asleep.set()
        await asyncio.Event().wait()

    async def talk() -> None:
        async with RawTestServer(elsewhere) as other:

            async def away(request: web.BaseRequest) -> web.Response:
                raise web.HTTPTemporaryRedirect(other.make_url(request.path))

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
    assert reached == []
