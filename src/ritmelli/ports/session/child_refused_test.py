import asyncio
import json
from collections.abc import Mapping
from unittest.mock import Mock

import pytest
from aiohttp import web
from aiohttp.test_utils import RawTestServer

from ritmelli.ports.session.child_test import SKIP, STOP, Bench, between
from ritmelli.ports.session.commands import Commands
from ritmelli.ports.session.link import Link
from ritmelli.ports.session.link_test import until
from ritmelli.ports.session.local_app import NotRemote
from ritmelli.ports.session.local_app_test import TOKEN
from ritmelli.ports.session.relay_test import FROM_SERVER, SHARED, Relay
from ritmelli.transports.http_local import REMOTE


def framed(*texts: str) -> bytes:
    """In one write, so the child reads them all in one turn."""
    return b"".join(bytes([0x81, len(each)]) + each.encode() for each in texts)


def test_each_way_a_link_ends_gives_its_reason_or_is_a_drop_and_the_next_link(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    says, takes = Link.say, Commands.take
    ends = FROM_SERVER["the call ended"], FROM_SERVER["nobody used it"]
    skip, stop, end, idle = map(json.dumps, (SKIP, STOP, *ends))
    full, broken = Mock(side_effect=ConnectionError), SHARED["refused_from_server"]
    ways = [(takes, framed(each["text"]), False, "refused") for each in broken]
    ways += [
        (takes, b"\x88\x02" + (4401).to_bytes(2), False, "expired"),
        (takes, b"\x88\x02" + (1001).to_bytes(2), False, None),
        (takes, b"", True, None),
        (full, framed(skip, skip), False, None),
        (full, framed(skip, skip, idle), False, "idle"),
        (full, framed(skip) + b"\x88\x02" + (4401).to_bytes(2), False, "expired"),
        (takes, framed(stop), False, None),
        (takes, framed(stop, end), True, "call_ended"),
    ]

    async def said(bench: Bench) -> None:
        take, frames, lets_go, reason = ways.pop()
        failed = asyncio.Event()

        async def say(link: Link, message: Mapping[str, object] | str) -> None:
            if isinstance(message, str):
                assert bench.said[-1:] == ["linked"]
                await failed.wait()
            elif message["type"] != "reply":
                assert bench.said[-1:] != ["linked"]
                return await says(link, message)
            failed.set()
            raise ConnectionResetError

        monkeypatch.setattr(Link, "say", say)
        monkeypatch.setattr(Commands, "take", take)
        await bench.heard(2)
        socket, wire = bench.relay.open[-1]
        monkeypatch.setattr(asyncio.get_running_loop(), "time", lambda: 0)
        wire.write(frames)
        if lets_go:
            wire.close()
        await until(lambda: bench.relay.requests[1:] or bench.ended.done())
        if reason is None:
            assert (bench.said, len(bench.relay.requests)) == (["linked", "lost"], 2)
        else:
            assert (await bench.ended, bench.said) == (reason, ["linked"])
            assert len(bench.relay.requests) == 1
        await until(lambda: socket.closed)
        assert lets_go or socket.close_code == (4400 if reason == "refused" else 1000)
        assert {each.path for each in bench.sent} == {"/api/events"}

    while ways:
        between(request, said)


def test_only_an_app_that_gives_the_remote_role_has_a_link() -> None:
    async def talk(*roles: str) -> tuple[int, list[object]]:
        async def stream(request: web.BaseRequest) -> web.StreamResponse:
            await (response := web.StreamResponse()).prepare(request)
            for role, turns in zip(roles, (1000, 10**5), strict=False):
                await until(lambda: relay.messages[4:], turns)
                caps = [json.dumps({"role": role, "commands": [n]}) for n in "abc"]
                told = "".join(f"event: caps\ndata: {each}\n\n" for each in caps)
                told += 'event: state\ndata: {"rev": 2, "state": {}}\n\n'
                await response.write(told.encode())
            return response

        async with (relay := Relay()), RawTestServer(stream) as app:
            with pytest.raises(NotRemote):
                await Bench(app.make_url("/").port, relay, []).ended
            await until(lambda: not relay.open)
            given = [each.get("commands", each["type"]) for each in relay.messages]
            return len(relay.requests), given

    assert [asyncio.run(talk(each)) for each in ("pc", "phone")] == [(0, [])] * 2
    due = ["hello", ["a"], ["b"], ["c"], "state"]
    assert asyncio.run(talk("remote", "pc")) == (1, due)


def test_a_redirect_to_the_app_and_a_stop_before_the_link_leave_nothing_open(
    request: pytest.FixtureRequest,
) -> None:
    async def redirected(bench: Bench) -> None:
        bench.relay.redirect = f"http://127.0.0.1:{bench.port}/api/events"
        assert (await bench.ended, bench.said) == ("unreachable", [])
        assert len(bench.relay.requests) > 1
        assert {each.headers.get(REMOTE) for each in bench.sent} == {TOKEN}

    async def stopped(bench: Bench) -> None:
        bench.left.put_nowait("host_left")
        assert (await bench.ended, bench.said) == ("host_left", [])
        assert bench.relay.requests == []

    between(request, redirected)
    between(request, stopped)
