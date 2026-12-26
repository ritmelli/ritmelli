import asyncio
import gc
from collections.abc import Mapping
from concurrent.futures import Future
from typing import Any

import pytest

from ritmelli.kernel.command_test import Done
from ritmelli.kernel.keeper import Reply
from ritmelli.ports.session.child_test import SKIP, STOP, Bench, between, until
from ritmelli.ports.session.link import Link
from ritmelli.ports.session.local_app_test import planted
from ritmelli.ports.session.relay_test import AGAIN, FROM_PC, HELLO, Relay, Socket

BACK = ["linked", "lost", "linked"]


@pytest.mark.parametrize("sees_drops", [True, False])
def test_a_skip_held_over_a_drop_runs_once_and_answers_on_the_next_link(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch, sees_drops: bool
) -> None:
    given, asked = planted(request), list[object]()
    held = [Future[Reply](), Future[Reply]()]

    def submit(*call: object) -> Future[Reply]:
        asked.append(call)
        return held[len(asked) - 1]

    async def said(bench: Bench) -> None:
        relay, relay.sees_drops = bench.relay, sees_drops
        await bench.heard(3)
        again = AGAIN | {"resume": relay.resume}
        await bench.ask(SKIP)
        await until(lambda: asked)
        relay.open[-1][1].abort()
        messages = await bench.heard(6)
        assert (messages[0], messages[3]) == (HELLO, again)
        await bench.ask(SKIP, STOP)
        await bench.heard(8)
        held[0].set_result(Reply(1, Done(1), None))
        await bench.heard(9)
        await bench.ask(SKIP | {"id": "a9"}, STOP | {"id": "a6"})
        await until(lambda: asked[1:])
        await bench.heard(11)
        assert await bench.leave("host_left") == "host_left"
        assert bench.said == BACK
        shown = [each.get("id", each["type"]) for each in messages[6:-1]]
        assert shown == ["a5", "state", "a2", "a6", "state"]
        assert messages[-1] == FROM_PC["the app closed"]

    monkeypatch.setattr(given[0], "submit", submit)
    between(request, said, given)


class Cutting(Relay):
    """Loses the first welcome, and drops the second link before its caps."""

    async def heard(self, socket: Socket, /, *due: str) -> dict[str, Any]:
        if due == ("caps",) and len(self.messages) == 2:
            self.open[-1][1].close()
        message = await super().heard(socket, *due)
        if len(self.messages) == 1:
            self.open[-1][1].close()
        return message


def test_each_link_opens_with_the_secret_of_the_last_welcome_that_came(
    request: pytest.FixtureRequest,
) -> None:
    async def said(bench: Bench) -> None:
        messages = await bench.heard(5)
        assert messages[:2] == [HELLO, HELLO]
        assert messages[2].keys() == AGAIN.keys()
        again = AGAIN | {"resume": bench.relay.resume}
        bench.relay.open[-1][1].abort()
        await bench.heard(8)
        assert (messages[5], bench.said[-3:]) == (again, BACK)
        assert await bench.leave("host_ended") == "host_ended"

    between(request, said, made=Cutting)


def test_a_link_that_takes_no_more_drops_and_leaves_nothing_to_the_next_one(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    says, links = Link.say, list[Link]()
    asks = [STOP | {"id": str(n)} for n in range(101)]

    async def clogged(link: Link, message: Mapping[str, object] | str) -> None:
        links.extend([] if link in links else [link])
        match links.index(link), message:
            case (0, {"type": "caps"}) | (2, {"type": "reply", "id": "7"}):
                raise ConnectionResetError
            case 1, {"type": "reply"}:
                await asyncio.Event().wait()
            case _:
                await says(link, message)

    async def gone(link: Link, reason: str) -> None:
        await asyncio.sleep(0.01)
        links.clear()
        raise ConnectionResetError

    async def said(bench: Bench) -> None:
        messages = await bench.heard(4)
        await bench.ask(*asks)
        await bench.heard(7)
        link = ["hello", "caps", "state"]
        assert [each["type"] for each in messages] == ["hello", *link, *link]
        assert (messages[1].keys(), bench.said) == (AGAIN.keys(), BACK)
        await bench.ask(*asks)
        await until(lambda: "100" in [each.get("id") for each in messages])
        gc.collect()
        monkeypatch.setattr(Link, "end", gone)
        assert await bench.leave("host_ended") == "host_ended"
        assert (bench.said, links) == (BACK, [])

    monkeypatch.setattr(Link, "say", clogged)
    between(request, said)
