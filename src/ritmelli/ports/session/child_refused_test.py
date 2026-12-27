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


@pytest.mark.timeout(30)
def test_each_way_a_link_ends_gives_its_reason_or_is_a_drop_and_the_next_link(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Where the relay lets go, the snapshot fails before the child reads a thing. If
    not, it fails with a reply, or once the link is over, as one aiohttp still packs."""
    says, reads, broken = Link.say, Link.messages, SHARED["refused_from_server"]
    good = STOP, FROM_SERVER["nobody used it"], FROM_SERVER["the call ended"]
    texts = map(str.encode, [*map(json.dumps, good), *(e["text"] for e in broken)])
    stop, idle, over, *bad = (b"\x81\x7e" + len(t).to_bytes(2) + t for t in texts)
    ways = [(False, each, False, "refused") for each in bad]
    ways += [
        (False, b"", True, None),
        (True, stop * 102, False, None),
        (True, stop * 102 + idle, False, "idle"),
        (True, stop * 102 + bad[0], False, "refused"),
        (False, stop, False, None),
        (False, stop + over, False, "call_ended"),
        (False, stop + over, True, "call_ended"),
        (False, b"\x88\x02" + (4401).to_bytes(2), True, "expired"),
    ]

    async def said(bench: Bench) -> None:
        clogged, frames, lets_go, reason = ways.pop()
        failed, drop = asyncio.StreamReader(), ConnectionResetError()

        async def say(link: Link, message: Mapping[str, object] | str) -> None:
            if isinstance(message, str):
                assert bench.said[-1:] == ["linked"]
                while lets_go:
                    await says(link, message)
                await asyncio.shield(failed.read())
            elif message["type"] != "reply":
                assert bench.said[-1:] != ["linked"]
                return await says(link, message)
            elif clogged:
                await asyncio.Event().wait()
            failed.set_exception(drop)
            raise drop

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
        await until(lambda: bench.relay.requests[1:] or bench.ended.done())
        assert (
            bench.ended.done() and bench.ended.result(),
            bench.said,
            len(bench.relay.requests),
        ) == ((reason, ["linked"], 1) if reason else (False, ["linked", "lost"], 2))
        failed.set_exception(drop) if reason else None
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

    assert asyncio.run(talk("pc")) == (0, [])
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
