import asyncio

import pytest
from aiohttp import ClientSession, DummyCookieJar, web
from aiohttp.test_utils import make_mocked_request

from ritmelli.features.pairing.disconnect import Disconnect
from ritmelli.features.pairing.ops.hashed import hashed
from ritmelli.features.pairing.state import PairingState, Phone, PhoneOnline, PhoneSeen
from ritmelli.kernel import Role, State
from ritmelli.kernel.command import Registry
from ritmelli.kernel.contract import contract
from ritmelli.kernel.effect import executors
from ritmelli.kernel.keeper import Keeper
from ritmelli.kernel.keeper_test import started
from ritmelli.transports import phone
from ritmelli.transports.events_test import EVENTS, heard, leaving
from ritmelli.transports.http_local import COOKIE, PHONE
from ritmelli.transports.http_local_test import Client, served
from ritmelli.transports.phone import by_address, by_cookie, online

TWO = (Phone("p1", "", "", "", hashed("one")), Phone("p2", "", "", "", hashed("two")))


def keyed(key: str, /) -> dict[str, str]:
    return {"Cookie": f"{COOKIE}={key}"}


def from_phone(path: str, key: str, /) -> web.Request:
    return make_mocked_request("GET", path, headers=keyed(key))


def test_the_loopback_is_the_pc_and_a_phone_is_known_only_by_its_cookie() -> None:
    paired = Phone("p1", "Android · Chrome", "", "", hashed("good-key"))
    state = State().put(PairingState(phones=(paired,)))
    role_of = by_address(Keeper(Registry({}, (PairingState,), {}), {}, state))
    asked: list[tuple[str, dict[str, str]]] = [
        ("127.0.0.1", {}),
        ("192.0.2.5", {}),
        ("192.0.2.5", keyed("good-key")),
    ]
    seen: list[tuple[Role, str | None]] = []
    for remote, headers in asked:
        request = make_mocked_request("GET", "/", headers=headers).clone(remote=remote)
        seen.append((role_of(request), request.get(PHONE)))
    assert seen == [(Role.PC, None), (Role.PUBLIC, None), (Role.PHONE, "p1")]


def test_a_phone_is_seen_at_its_first_api_request_and_again_only_300_s_later(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = State().put(PairingState(phones=TWO))
    keeper = Keeper(Registry({}, (PairingState,), {}), {}, state)
    posted: list[PhoneSeen] = []
    moment = [0.0]
    monkeypatch.setattr(keeper, "post", posted.append)
    monkeypatch.setattr(phone, "clock", lambda: moment[0])
    role_of = by_cookie(keeper)
    listening = from_phone("/api/events", "one")
    steps = [
        (0.0, listening),
        (0.0, from_phone("/api/command/skip", "one")),
        (0.0, from_phone("/api/events", "two")),
        (299.0, from_phone("/api/command/skip", "one")),
        (300.0, from_phone("/t/ritmelli/", "one")),
        (300.0, from_phone("/api/command/skip", "one")),
        (600.0, listening),
    ]
    counts: list[int] = []
    for at, request in steps:
        moment[0] = at
        role_of(request)
        counts.append(len(posted))
    assert counts == [1, 1, 2, 2, 2, 3, 3]
    assert [(each.id, each.at[19:]) for each in posted] == [
        ("p1", "+00:00"),
        ("p2", "+00:00"),
        ("p1", "+00:00"),
    ]


def test_the_events_of_a_disconnected_phone_say_so_and_end_and_another_phones_go_on(
    request: pytest.FixtureRequest,
) -> None:
    registry = Registry({"disconnect": Disconnect}, (PairingState,), {})
    state = State().put(PairingState(phones=TWO))
    found = executors("mock", ("ritmelli.storage",))
    keeper = started(request, Keeper(registry, found, state))

    async def talk(client: Client) -> list[object]:
        url = client.make_url(EVENTS)
        async with (
            ClientSession(cookie_jar=DummyCookieJar()) as phones,
            phones.get(url, headers=keyed("one")) as left,
            phones.get(url, headers=keyed("two")) as stays,
        ):
            for each in (left, stays):
                await heard(each)
                await heard(each)
            asked = keeper.submit("disconnect", {"id": "p1"}, Role.PC, "")
            await asyncio.wrap_future(asked)
            return [await heard(left), await left.content.read(), await heard(stays)]

    said = served((keeper, contract(registry)), by_cookie(keeper), talk)
    assert said[:2] == [("disconnected", {}), b""]
    assert said[2] == ("state", {"rev": 1, "state": {"pairing": {}}})


def test_a_phone_is_online_from_its_first_open_events_to_the_last_one_it_closes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registry = Registry({}, (PairingState,), {})
    keeper = Keeper(registry, {}, State().put(PairingState(phones=TWO)))
    posted: list[object] = []
    monkeypatch.setattr(keeper, "post", posted.append)

    async def talk(client: Client) -> list[list[object]]:
        left = leaving(keeper, monkeypatch)
        said: list[list[object]] = []

        def mark() -> None:
            said.append([each for each in posted if isinstance(each, PhoneOnline)])

        url = client.make_url(EVENTS)
        async with ClientSession(cookie_jar=DummyCookieJar()) as tabs:
            stranger = await tabs.get(url)
            first = await tabs.get(url, headers=keyed("one"))
            mark()
            second = await tabs.get(url, headers=keyed("one"))
            mark()
            for each in (first, second, stranger):
                each.close()
                await left.get()
                mark()
        return said

    up, down = PhoneOnline("p1", True), PhoneOnline("p1", False)
    given = (keeper, contract(registry))
    talked = served(given, by_cookie(keeper), talk, online(keeper))
    assert talked == [[up], [up], [up], [up, down], [up, down]]
