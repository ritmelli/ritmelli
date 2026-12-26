import asyncio
import json
import os
import sys
import threading
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, NoReturn

import pytest
from aiohttp import web
from aiohttp.test_utils import BaseTestServer, RawTestServer

from ritmelli.kernel import Role
from ritmelli.ports.process.child import open_child
from ritmelli.ports.session import child
from ritmelli.ports.session.child import Asked
from ritmelli.ports.session.child_test import SKIP
from ritmelli.ports.session.local_app_test import TOKEN, by_token, planted
from ritmelli.ports.session.relay_test import FROM_PC, FROM_SERVER, HELLO, Relay
from ritmelli.ports.voice_changer.child_test import source as source
from ritmelli.transports.http_local_test import Client, served

type How = Callable[[Started, Relay], Awaitable[None]]

STARTS_S = 20
RUN = """
import asyncio, random, socket, sys, time
from ritmelli.ports.session import child, local_app, relink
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
child.LEAVE_S = 60
def looks(*_, **__):
    print("looks", flush=True)
    time.sleep(60)
socket.getaddrinfo = looks
"""
GIVES_UP = "relink.UNREACHABLE_S = 0.5"
ASKS_AGAIN_AT_ONCE = "local_app.RECONNECT_S = 0"
CLOSES_FOREVER = """
child.LEAVE_S = 0.2
child.Link.close = lambda *_: asyncio.sleep(60)
"""


async def until(seen: Callable[[], object]) -> None:
    while not seen():
        await asyncio.sleep(0.001)


def gives(events: str) -> RawTestServer:
    async def stream(_: web.BaseRequest) -> web.Response:
        return web.Response(text=events)

    return RawTestServer(stream)


def asked_of(app: Client | BaseTestServer, relay: Relay) -> Asked:
    port, address = app.make_url("/").port, str(relay.make_url("/").origin())
    assert port is not None
    return Asked(address, HELLO["app"], port, TOKEN, HELLO["invite"])


def first_line(asked: Asked, voice: bool = False) -> str:
    return json.dumps(asked._asdict() | {"abi": "C:\\Users\\Zoé\\abi", "voice": voice})


class Started:
    """A child in a process of its own, as the app opens it."""

    def __init__(self, asked: Asked, before: str = "", voice: bool = False) -> None:
        self.said, self.told = list[str | None](), list[str]()
        others = {*threading.enumerate()}
        argv = [sys.executable, "-c", RUN.format(before)]
        self.child = open_child(argv, self.said.append, self.told.append, None)
        self.readers = {*threading.enumerate()} - others
        self.child.send(first_line(asked, voice))

    async def until_said(self, line: str) -> None:
        await until(lambda: line in self.said)

    async def ended(self, within: float = 2) -> tuple[object, ...]:
        """The exit code, the lines, and the place of each fault with whether it opens a
        report. A child has 2 s to leave."""
        code = await asyncio.to_thread(self.child.wait, within)
        self.child.kill()
        for reader in self.readers:
            await asyncio.to_thread(reader.join)
        faults = [json.loads(line.removeprefix("fault ")) for line in self.told]
        where = [(each["where"], each["opens"]) for each in faults]
        return code, self.said[:-1], where


async def stop(started: Started, _: Relay) -> None:
    for line in ("voice on", "voice off", "stop"):
        started.child.send(line)


async def close(started: Started, _: Relay) -> None:
    started.child.close()


async def end(_: Started, relay: Relay) -> None:
    await relay.open[-1][0].send_json(FROM_SERVER["the call ended"])


async def drop_and_refuse(started: Started, relay: Relay) -> None:
    relay.live.clear()
    relay.open[-1][1].abort()
    await started.until_said("ended expired")


async def close_after_a_skip(started: Started, relay: Relay) -> None:
    await relay.open[-1][0].send_json(SKIP)
    await until(lambda: relay.messages[3:])
    started.child.close()


def test_an_input_of_another_form_gets_the_usage_and_2(
    monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setattr(child, "session", pytest.fail)
    asked = Asked("https://relay.invalid", "1.2.0", 1, TOKEN, HELLO["invite"])
    line = first_line(asked)
    good: dict[str, Any] = json.loads(line)
    short = [{k: v for k, v in good.items() if k != left_out} for left_out in good]
    nulls = [good | {name: None} for name in good]
    crooked = ["", "\n", line[:-1], "null", "[]", *map(json.dumps, short + nulls)]
    with_args = [(args, line) for args in (["x"], ["", ""], [line])]
    for args, given in [*with_args, *(([], each) for each in crooked)]:
        (tmp_path / "input").write_text(given, "utf-8")
        with (tmp_path / "input").open(encoding="utf-8") as opened:
            monkeypatch.setattr(sys, "stdin", opened)
            assert child.main(args) == 2
    monkeypatch.setattr(sys, "stdin", None)
    assert child.main([]) == 2
    out, usage = capfd.readouterr()
    assert (out, usage) == ("", f"{child.USAGE}\n" * (len(crooked) + 4))
    assert [name for name in good if f" {name}" not in usage] == []


def test_a_child_that_something_holds_says_the_same_reason_and_is_gone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    did: list[object] = []

    def say_to_an_app_that_died(line: str) -> None:
        did.append(line)
        raise BrokenPipeError

    def gone(code: int) -> NoReturn:
        did.append(code)
        raise SystemExit

    monkeypatch.setattr(child, "sleep", did.append)
    monkeypatch.setattr(os, "_exit", gone)
    for say in (did.append, say_to_an_app_that_died):
        monkeypatch.setattr(child, "say", say)
        for lines, reason in (
            (["voice on\n", "voice off\n", "stop\n", "late\n"], "host_ended"),
            (["stop"], "host_ended"),
            (["voice off\n", "unstoppable\n"], "host_left"),
            ([], "host_left"),
        ):
            did.clear()
            with pytest.raises(SystemExit):
                child.listen(lines, did.append)
            assert did == [reason, child.LEAVE_S, f"ended {reason}", 0]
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
        all_linked = asyncio.Barrier(5)

        async def ended(how: How) -> tuple[object, ...]:
            async with (relay := Relay()):
                started = Started(asked_of(client, relay), voice=how is stop)
                await until(lambda: relay.messages[2:])
                await all_linked.wait()
                await how(started, relay)
                exit_ = await started.ended()
                assert relay.messages[0] == HELLO
                told = [m for m in relay.messages if m["type"] in ("reply", "end")]
                return *exit_, *told

        stopped, closed = FROM_PC["the person pressed stop"], FROM_PC["the app closed"]
        away = FROM_PC["a command the app did not answer"] | {"id": "a2", "rev": 0}
        ways = stop, close, end, drop_and_refuse, close_after_a_skip
        assert await asyncio.gather(*map(ended, ways)) == [
            (0, ["linked", "ended host_ended"], [], stopped),
            (0, ["linked", "ended host_left"], [], closed),
            (0, ["linked", "ended call_ended"], []),
            (0, ["linked", "lost", "ended expired"], []),
            (0, ["linked", "ended host_left"], [("skip", False)], away, closed),
        ]

    served(planted(request), role_of, talk)


@pytest.mark.timeout(30)
def test_an_error_ends_with_1_and_leaves_none_of_its_text() -> None:
    secrets = [HELLO["invite"], TOKEN]
    caps = 'event: caps\ndata: {"role": "remote", "commands": []}\n\n'
    torn = f"{caps}event: state\ndata: {' '.join(secrets)}\n\n"
    other_role = f"{caps}{caps.replace('remote', 'pc')}"

    async def talk() -> None:
        for events, kind in (torn, "ValueError"), (other_role, "NotRemote"):
            async with gives(events) as app, (relay := Relay()):
                started = Started(asked_of(app, relay))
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
            started = Started(asked_of(client, relay), CHECKED)
            await until(lambda: relay.requests[1:])
            started.child.close()
            said = ["True", "True", "ended host_left"]
            assert await started.ended() == (0, said, [])
            assert {*roles} == {Role.REMOTE}

    served(planted(request), role_of, talk)


@pytest.mark.timeout(30)
def test_nothing_that_hangs_holds_a_child_once_its_session_is_over(
    request: pytest.FixtureRequest,
) -> None:
    streams, refuses = list[web.Request](), asyncio.Event()

    def role_of(sent: web.Request, /) -> Role:
        streams.append(sent)
        return Role.PC if refuses.is_set() else by_token(sent)

    async def talk(client: Client) -> None:
        async with (relay := Relay()):
            asked = asked_of(client, relay)
            named = asked._replace(relay="https://relay.invalid")
            failed = Started(named, LOOKS_FOREVER + ASKS_AGAIN_AT_ONCE)
            await failed.until_said("looks")
            refuses.set()
            assert streams[0].transport is not None
            streams[0].transport.close()
            fault = "session", True
            assert await failed.ended(STARTS_S) == (1, ["looks"], [fault])
            refuses.clear()
            closed = Started(named, LOOKS_FOREVER)
            await closed.until_said("looks")
            closed.child.close()
            assert await closed.ended() == (0, ["looks", "ended host_left"], [])
            gave_up = await Started(named, LOOKS_FOREVER + GIVES_UP).ended(STARTS_S)
            assert gave_up == (0, ["looks", "ended unreachable"], [])
            for order, reason in ("stop", "host_ended"), ("voice off", "host_left"):
                relay.live["invite", asked.invite] = ""
                held = Started(asked, CLOSES_FOREVER)
                await held.until_said("linked")
                held.child.send(order)
                held.child.close()
                assert await held.ended() == (0, ["linked", f"ended {reason}"], [])
                assert relay.messages[-1] == {"type": "end", "reason": reason}

    served(planted(request), role_of, talk)
