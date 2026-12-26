import asyncio
import json
import os
import sys
import threading
from collections.abc import Awaitable, Callable
from functools import partial
from io import StringIO
from typing import Any, NoReturn
from unittest.mock import AsyncMock

import pytest
from aiohttp import web
from aiohttp.test_utils import RawTestServer

from ritmelli.kernel import Role
from ritmelli.ports.process.child import open_child
from ritmelli.ports.session import child
from ritmelli.ports.session.child_test import SKIP
from ritmelli.ports.session.local_app_test import TOKEN, by_token, planted
from ritmelli.ports.session.relay_test import FROM_PC, FROM_SERVER, HELLO, Relay
from ritmelli.ports.voice_changer.child_test import source as source
from ritmelli.transports.http_local_test import Client, served

type How = Callable[[Started, Relay], Awaitable[None]]

STARTS_S = 20
RUN = """
import asyncio, random, socket, sys, threading, time
from ritmelli.ports.session import child, local_app
{}
sys.exit(child.main([]))
"""
CHECKED = """
opens, clock = child.Outbound, child.Clock
timed = [time.monotonic, asyncio.sleep, random.random]
def checked(tls):
    print(tls.check_hostname and tls.cert_store_stats()["x509_ca"] > 0, flush=True)
    return opens(tls)
child.Outbound = checked
child.Clock = lambda *of: print([*of] == timed, flush=True) or clock(*of)
"""
LOOKS_FOREVER = """
child.LEAVE_S, local_app.RECONNECT_S = 60, 0
sys.stdin.reconfigure(encoding="ascii", errors="strict")
threading.excepthook = lambda _: None
def looks(*_, **__):
    print("looks", flush=True)
    time.sleep(60)
socket.getaddrinfo = looks
"""
CLOSES_FOREVER = """
child.LEAVE_S = 0.2
child.Link.close = lambda *_: asyncio.sleep(60)
"""
ASKED = child.Asked("https://relay.invalid", HELLO["app"], 1, TOKEN, HELLO["invite"])
LINE: dict[str, Any] = ASKED._asdict() | {"voice": False, "abi": ""}
CAPS = 'event: caps\ndata: {"role": "remote", "commands": []}\n\n'


async def until(seen: Callable[[], object]) -> None:
    while not seen():
        await asyncio.sleep(0.001)


class Started:
    """A child in a process of its own, as the app opens it."""

    def __init__(self, port: int | None, relay: Relay | None, before: str = "") -> None:
        self.said, self.told = list[str | None](), list[str]()
        others = {*threading.enumerate()}
        argv = [sys.executable, "-c", RUN.format(before)]
        self.child = open_child(argv, self.said.append, self.told.append, None)
        self.readers = {*threading.enumerate()} - others
        to = {"relay": str(relay.make_url("/").origin())} if relay else {}
        voice = "child.Voice" in before
        self.child.send(json.dumps(LINE | to | {"port": port, "voice": voice}))

    async def ended(self, within: float = 2) -> tuple[object, ...]:
        """The exit code, the lines, and each fault: its place and if it is reported."""
        code = await asyncio.to_thread(self.child.wait, within)
        self.child.kill()
        for reader in self.readers:
            await asyncio.to_thread(reader.join)
        faults = [json.loads(line.removeprefix("fault ")) for line in self.told]
        where = [(each["where"], each["opens"]) for each in faults]
        return code, self.said[:-1], where


async def stop(started: Started, relay: Relay) -> None:
    """The child leaves only once a relay that reads late has heard it."""
    relay.open[-1][1].pause_reading()
    started.child.send("stop")
    assert await asyncio.to_thread(started.child.wait, 0.3) is None
    relay.open[-1][1].resume_reading()


async def end(_: Started, relay: Relay) -> None:
    await relay.open[-1][0].send_json(FROM_SERVER["the call ended"])


async def drop_and_refuse(started: Started, relay: Relay) -> None:
    relay.live.clear()
    relay.open[-1][1].abort()
    await until(lambda: "ended expired" in started.said)


async def close_after_a_skip(started: Started, relay: Relay) -> None:
    await relay.open[-1][0].send_json(SKIP)
    await until(lambda: relay.messages[3:])
    started.child.close()


def test_an_input_of_another_form_gets_the_usage_and_2(
    monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(child, "session", pytest.fail)
    line = json.dumps(LINE)
    short = [{k: v for k, v in LINE.items() if k != left_out} for left_out in LINE]
    nulls = [LINE | {name: None} for name in LINE]
    crooked = [line[:-1], *map(json.dumps, short + nulls)]
    for args, given in [([line], line), *(([], each) for each in crooked)]:
        monkeypatch.setattr(sys, "stdin", StringIO(given))
        assert child.main(args) == 2
    monkeypatch.setattr(sys, "stdin", None)
    assert child.main([]) == 2
    out, usage = capfd.readouterr()
    assert (out, usage) == ("", f"{child.USAGE}\n" * (len(crooked) + 2))
    assert [name for name in LINE if f" {name}" not in usage] == []


def test_a_child_that_something_holds_says_the_same_reason_and_is_gone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    did: list[object] = []

    def stops(what: object, error: type[BaseException] = BrokenPipeError) -> NoReturn:
        did.append(what)
        raise error

    monkeypatch.setattr(child, "sleep", did.append)
    monkeypatch.setattr(child, "say", stops)
    monkeypatch.setattr(os, "_exit", partial(stops, error=SystemExit))
    for lines, *turns, reason in (
        (["voice on\n", "stop\n", "voice off\n"], "voice on", "host_ended"),
        (["voice off\n", "unstoppable\n"], "voice off", "host_left"),
    ):
        did.clear()
        with pytest.raises(SystemExit):
            child.listen(lines, did.append)
        assert did == [*turns, reason, child.LEAVE_S, f"ended {reason}", 0]
    assert child.LEAVE_S < 2


@pytest.mark.timeout(30)
def test_the_process_says_why_the_session_ended_and_an_expected_end_opens_no_report(
    request: pytest.FixtureRequest,
) -> None:
    def role_of(sent: web.Request, /) -> Role:
        """An app that closes answers no command."""
        if sent.method == "POST":
            raise asyncio.CancelledError
        return by_token(sent)

    async def talk(client: Client) -> None:
        all_linked = asyncio.Barrier(4)

        async def ended(how: How) -> tuple[object, ...]:
            async with (relay := Relay()):
                started = Started(client.port, relay)
                await until(lambda: relay.messages[2:])
                await all_linked.wait()
                await how(started, relay)
                exit_ = await started.ended()
                assert relay.messages[0] == HELLO
                told = [m for m in relay.messages if m["type"] in ("reply", "end")]
                return *exit_, *told

        stopped, closed = FROM_PC["the person pressed stop"], FROM_PC["the app closed"]
        away = FROM_PC["a command the app did not answer"] | {"id": "a2", "rev": 0}
        ways = stop, end, drop_and_refuse, close_after_a_skip
        assert await asyncio.gather(*map(ended, ways)) == [
            (0, ["linked", "ended host_ended"], [], stopped),
            (0, ["linked", "ended call_ended"], []),
            (0, ["linked", "lost", "ended expired"], []),
            (0, ["linked", "ended host_left"], [("skip", False)], away, closed),
        ]

    served(planted(request), role_of, talk)


@pytest.mark.timeout(30)
def test_an_error_ends_with_1_and_leaves_none_of_its_text() -> None:
    secrets = [HELLO["invite"], TOKEN]
    torn = f"{CAPS}event: state\ndata: {' '.join(secrets)}\n\n"
    other_role = f"{CAPS}{CAPS.replace('remote', 'pc')}"

    async def talk() -> None:
        for events, kind in (torn, "ValueError"), (other_role, "NotRemote"):
            gives = AsyncMock(return_value=web.Response(text=events))
            async with RawTestServer(gives) as app, (relay := Relay()):
                started = Started(app.make_url("/").port, relay)
                code, said, faults = await started.ended(within=STARTS_S)
                assert (code, faults) == (1, [("session", True)])
                [told] = started.told
                assert f'"type": "{kind}"' in told
                out = f"{told} {said}"
                assert [each for each in (*secrets, "ended") if each in out] == []

    asyncio.run(talk())


@pytest.mark.timeout(30)
def test_a_redirect_of_the_relay_to_the_app_asks_it_nothing(
    request: pytest.FixtureRequest,
) -> None:
    roles: list[Role] = []

    def role_of(sent: web.Request, /) -> Role:
        roles.append(by_token(sent))
        return roles[-1]

    async def talk(client: Client) -> None:
        async with (relay := Relay()):
            relay.redirect = str(client.make_url("/api/events"))
            started = Started(client.port, relay, CHECKED)
            await until(lambda: relay.requests[1:])
            started.child.close()
            assert await started.ended() == (0, ["True", "True", "ended host_left"], [])
            assert {*roles} == {Role.REMOTE}

    served(planted(request), role_of, talk)


@pytest.mark.timeout(30)
def test_nothing_that_hangs_holds_a_child_once_its_session_is_over(
    request: pytest.FixtureRequest,
) -> None:
    streams, refuses = list[Any](), asyncio.Event()

    def role_of(sent: web.Request, /) -> Role:
        streams.append(sent)
        return Role.PC if refuses.is_set() else by_token(sent)

    async def talk(client: Client) -> None:
        async with (relay := Relay()):
            failed = Started(client.port, None, LOOKS_FOREVER)
            await until(lambda: "looks" in failed.said)
            failed.child.write(f"{HELLO['invite']} \u00e9\n".encode())
            await until(lambda: failed.told)
            assert HELLO["invite"] not in failed.told[0]
            refuses.set()
            streams[0].transport.close()
            faults = [("listen", True), ("session", True)]
            assert await failed.ended(STARTS_S) == (1, ["looks"], faults)
            refuses.clear()
            closed = Started(client.port, None, LOOKS_FOREVER)
            await until(lambda: "looks" in closed.said)
            closed.child.close()
            assert await closed.ended() == (0, ["looks", "ended host_left"], [])
            held = Started(client.port, relay, CLOSES_FOREVER)
            await until(lambda: "linked" in held.said)
            held.child.send("stop")
            assert await held.ended() == (0, ["linked", "ended host_ended"], [])
            assert relay.messages[-1] == FROM_PC["the person pressed stop"]

    served(planted(request), role_of, talk)
