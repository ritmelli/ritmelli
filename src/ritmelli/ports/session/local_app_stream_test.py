import asyncio
import json

import pytest
from aiohttp import web
from aiohttp.http_exceptions import LineTooLong
from aiohttp.test_utils import RawTestServer

from ritmelli.kernel import Role
from ritmelli.ports.session import local_app
from ritmelli.ports.session.local_app import NotRemote
from ritmelli.ports.session.local_app_test import TOKEN, by_token, linked, planted
from ritmelli.transports.http_local import REMOTE
from ritmelli.transports.http_local_test import Client, served

type Event = tuple[str, str]


def state(rev: int, shown: str = "{}") -> Event:
    return "state", f'{{"rev": {rev}, "state": {{"keeper_test": {shown}}}}}'


def ended_by[E: Exception](error: type[E], *events: Event) -> tuple[E, list[Event]]:
    opened: list[str] = []

    async def written(request: web.BaseRequest) -> web.StreamResponse:
        opened.append(request.path)
        response = web.StreamResponse()
        await response.prepare(request)
        for event, raw in events:
            await response.write(f"event: {event}\ndata: {raw}\n\n".encode())
        return response

    async def talk() -> tuple[E, list[Event]]:
        async with RawTestServer(written) as server:
            app, told = linked(server)
            with pytest.raises(error) as failed:
                await app.follow()
            await app.close()
        return failed.value, [told.get_nowait() for _ in range(told.qsize())]

    ended = asyncio.run(talk())
    assert opened == ["/api/events"]
    return ended


def test_the_remote_hears_its_caps_then_each_state_past_the_time_of_a_request(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    given, clock = planted(request), [0]

    def a_day_later(sent: web.Request, /) -> Role:
        clock.append(86_400)
        return by_token(sent)

    async def talk(client: Client) -> list[Event]:
        monkeypatch.setattr(asyncio.get_running_loop(), "time", lambda: sum(clock))
        app, told = linked(client)
        following = asyncio.create_task(app.follow())
        first = [await told.get(), await told.get()]
        clock.append(86_400)
        given[0].submit("skip", {}, Role.REMOTE, "one")
        after = await told.get()
        await app.close()
        await following
        return [*first, after]

    (event, raw), *states = served(given, a_day_later, talk)
    caps = json.loads(raw)
    assert (event, caps["role"], caps["commands"]) == ("caps", "remote", ["skip"])
    assert states == [state(0), state(1)]


def test_a_dropped_stream_opens_again_and_a_token_refused_there_ends_the_follow(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    given = planted(request)
    asked: list[web.Request] = []
    waited: list[float] = []
    roles = [Role.REMOTE]
    faults: list[type[BaseException]] = []

    def role_of(sent: web.Request, /) -> Role:
        asked.append(sent)
        if faults:
            raise faults.pop()
        return roles[-1]

    async def passed(seconds: float) -> None:
        waited.append(seconds)

    async def talk(client: Client) -> list[str]:
        app, told = linked(client)
        following = asyncio.create_task(app.follow())
        heard = [await told.get() for _ in range(2)]
        faults.extend([asyncio.CancelledError, asyncio.CancelledError, RuntimeError])
        assert asked[0].transport is not None
        asked[0].transport.close()
        heard += [await told.get() for _ in range(2)]
        roles.append(Role.PC)
        given[0].submit("skip", {}, Role.REMOTE, "one")
        with pytest.raises(NotRemote, match=r"^the app refused the remote token$"):
            await following
        assert "kernel.bad_token" in str(await app.post("skip", {}, "two"))
        await app.close()
        assert told.empty()
        return [event for event, _ in heard]

    monkeypatch.setattr(local_app, "sleep", passed)
    assert served(given, role_of, talk) == ["caps", "state"] * 2
    assert [1 < each < 3 for each in waited] == [True] * 4
    assert {each.headers.get(REMOTE) for each in asked} == {TOKEN}


def test_caps_of_another_role_or_with_no_json_end_the_follow_unheard() -> None:
    error, told = ended_by(NotRemote, ("caps", '{"role": "pc"}'), state(0))
    assert (str(error), told) == ("the app gave the role pc", [])
    assert ended_by(json.JSONDecodeError, ("caps", "{"))[1] == []


def test_a_state_near_the_limit_is_heard_and_one_past_it_ends_the_follow() -> None:
    long, too_long = (state(1, f' "{"x" * n}"') for n in (4_194_000, 4_195_000))
    _, told = ended_by(LineTooLong, long, too_long)
    assert told == [long]


def test_a_cancelled_follow_stays_cancelled(request: pytest.FixtureRequest) -> None:
    async def talk(client: Client) -> None:
        app, told = linked(client)
        following = asyncio.create_task(app.follow())
        await told.get()
        following.cancel()
        with pytest.raises(asyncio.CancelledError):
            await following
        await app.close()

    served(planted(request), by_token, talk)
