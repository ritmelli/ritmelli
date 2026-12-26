import asyncio
import json
from collections.abc import Mapping

import pytest
from aiohttp import web
from aiohttp.test_utils import RawTestServer

from ritmelli.ports.session.child_test import STOP, Bench, between, until
from ritmelli.ports.session.link import Link
from ritmelli.ports.session.local_app import NotRemote
from ritmelli.ports.session.local_app_test import TOKEN
from ritmelli.ports.session.relay_test import FROM_SERVER, SHARED, Relay
from ritmelli.transports.http_local import REMOTE


def framed(text: str) -> bytes:
    return bytes([0x81, len(text)]) + text.encode()


@pytest.mark.timeout(30)
def test_each_way_a_link_ends_gives_its_reason_or_is_a_drop_and_the_next_link(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Where the relay lets go, the snapshot fails before the child reads a thing."""
    says, reads, broken = Link.say, Link.messages, SHARED["refused_from_server"]
    ends = FROM_SERVER["nobody used it"], FROM_SERVER["the call ended"]
    stop, idle, over = (framed(json.dumps(each)) for each in (STOP, *ends))
    expired, dropped = (b"\x88\x02" + code.to_bytes(2) for code in (4401, 1001))
    ways = [(False, framed(each["text"]), False, "refused") for each in broken]
    ways += [
        (False, expired, False, "expired"),
        (False, dropped, False, None),
        (False, b"", True, None),
        (True, stop * 102, False, None),
        (True, stop * 102 + idle, False, "idle"),
        (False, stop, False, None),
        (False, stop + over, False, "call_ended"),
        (False, stop + over, True, "call_ended"),
        (False, expired, True, "expired"),
    ]

    async def said(bench: Bench) -> None:
        clogged, frames, lets_go, reason = ways.pop()
        failed = asyncio.Event()

        async def say(link: Link, message: Mapping[str, object] | str) -> None:
            if isinstance(message, str):
                assert bench.said[-1:] == ["linked"]
                await failed.wait()
                while lets_go:
                    await says(link, message)
            elif message["type"] != "reply":
                assert bench.said[-1:] != ["linked"]
                return await says(link, message)
            elif clogged:
                await asyncio.Event().wait()
            failed.set()
            raise ConnectionResetError

        monkeypatch.setattr(Link, "say", say)
        if lets_go:
            monkeypatch.setattr(Link, "messages", asyncio.StreamReader)
        await bench.heard(2)
        socket, wire = bench.relay.open[-1]
        monkeypatch.setattr(asyncio.get_running_loop(), "time", lambda: 0)
        monkeypatch.setattr(Link, "messages", reads)
        wire.write(frames)
        if lets_go:
            wire.close()
            failed.set()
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
