import asyncio
import json
from collections.abc import Callable
from contextlib import suppress
from typing import Any

import pytest
from aiohttp import ClientConnectionError, ClientResponse, ClientSession, web

from ritmelli.features.mix.state import MixState
from ritmelli.features.mix.volume import Volume
from ritmelli.kernel import Role, State
from ritmelli.kernel.codec import encode
from ritmelli.kernel.command import Registry
from ritmelli.kernel.contract import contract
from ritmelli.kernel.effect import executors
from ritmelli.kernel.keeper import Keeper, Snapshot
from ritmelli.kernel.keeper_test import Count, PlayQueued, started
from ritmelli.kernel.state import visible
from ritmelli.transports.http_local import ROLE, Newest, app
from ritmelli.transports.http_local_test import Client, Planted, served, uncounted

EVENTS = "/api/events"


def planted(request: pytest.FixtureRequest) -> Planted:
    named = {"play_queued": PlayQueued, "volume": Volume}
    registry = Registry(named, (MixState, Count), {})
    found = executors("mock", ("ritmelli.audio", "ritmelli.storage"))
    keeper = Keeper(registry, found, State().put(MixState(volume=0.5)))
    return started(request, keeper), contract(registry)


def phone(_: web.Request, /) -> Role:
    return Role.PHONE


async def heard(response: ClientResponse, /) -> tuple[str, Any]:
    event = await response.content.readuntil(b"\n\n")
    name, data = event.decode().strip().splitlines()
    return name.removeprefix("event: "), json.loads(data.removeprefix("data: "))


async def opening(client: Client, /) -> tuple[str, Any]:
    async with client.get(EVENTS) as response:
        return await heard(response)


async def volume(keeper: Keeper, level: float, /) -> None:
    await asyncio.wrap_future(keeper.submit("volume", {"level": level}, Role.PC, ""))


def mix(level: float, /) -> dict[str, object]:
    shown = visible(State().put(MixState(volume=level)), Role.PHONE)["mix"]
    return json.loads(encode(shown))


def leaving(keeper: Keeper, monkeypatch: pytest.MonkeyPatch, /) -> asyncio.Queue[None]:
    left: asyncio.Queue[None] = asyncio.Queue()
    subscribe = keeper.subscribe

    def spied(callback: Callable[[Snapshot], None], /) -> Callable[[], None]:
        cancel = subscribe(callback)

        def leave() -> None:
            cancel()
            left.put_nowait(None)

        return leave

    monkeypatch.setattr(keeper, "subscribe", spied)
    return left


def test_a_phone_hears_its_caps_with_the_run_of_the_app_then_its_part_of_each_new_state(
    request: pytest.FixtureRequest,
) -> None:
    given = planted(request)

    async def talk(client: Client) -> list[tuple[str, Any]]:
        async with client.get(EVENTS) as response:
            first = [await heard(response), await heard(response)]
            await volume(given[0], 0.3)
            return [*first, await heard(response), await opening(client)]

    told = served(given, phone, talk)
    run = told[0][1]["run"]
    caps = ("caps", {"role": "phone", "commands": ["volume"], "run": run})
    assert told == [
        caps,
        ("state", {"rev": 0, "state": {"mix": mix(0.5), "keeper_test": {}}}),
        ("state", {"rev": 1, "state": {"mix": mix(0.3), "keeper_test": {}}}),
        caps,
    ]
    assert served(given, phone, opening)[1]["run"] != run


def test_a_slow_reader_takes_the_newest_of_the_snapshots_put_before_it_reads() -> None:
    posted = [Snapshot(rev, State().put(Count(rev))) for rev in range(1, 51)]
    again = Snapshot(50, State())
    after = Snapshot(51, State())

    async def read() -> list[Snapshot | None]:
        newest = Newest(asyncio.get_running_loop())
        for each in [*posted, again]:
            newest.put(each)
        first = await newest.take()
        newest.put(after)
        return [first, await newest.take()]

    assert asyncio.run(read()) == [posted[-1], after]


def test_a_reader_that_leaves_cancels_its_subscription_under_a_plain_runner(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    given = planted(request)

    async def talk() -> None:
        left = leaving(given[0], monkeypatch)
        hosts: set[str] = set()
        runner = web.AppRunner(app(*given, phone, hosts, uncounted))
        await runner.setup()
        try:
            await web.TCPSite(runner, "127.0.0.1", 0).start()
            here = f"127.0.0.1:{runner.addresses[0][1]}"
            hosts.add(here)
            async with ClientSession() as session:
                async with session.get(f"http://{here}{EVENTS}") as response:
                    await heard(response)
            await asyncio.wait_for(left.get(), 1)
        finally:
            await runner.cleanup()

    asyncio.run(talk())


@pytest.mark.parametrize(
    "opened", [False, True], ids=["before the stream opens", "as its state is written"]
)
def test_a_reader_that_leaves_before_the_stream_opens_or_as_its_state_is_written_logs_no_error(
    opened: bool, request: pytest.FixtureRequest, caplog: pytest.LogCaptureFixture
) -> None:
    def closing(asked: web.Request, /) -> Role:
        if (ROLE in asked) is opened and asked.transport is not None:
            asked.transport.close()
        return Role.PHONE

    async def talk(client: Client) -> None:
        with suppress(ClientConnectionError):
            async with client.get(EVENTS) as response:
                await heard(response)

    served(planted(request), closing, talk)
    assert [record.getMessage() for record in caplog.records] == []


def test_the_events_end_when_the_app_stops(request: pytest.FixtureRequest) -> None:
    async def talk(client: Client) -> bytes:
        async with client.get(EVENTS) as response:
            await heard(response)
            await heard(response)
            await client.server.close()
            return await response.content.read()

    assert served(planted(request), phone, talk) == b""
