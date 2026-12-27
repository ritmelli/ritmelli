"""Never merged. How long the wait of the child between two commands is on Windows."""

import asyncio
import random
import time
from typing import Any

import pytest
from aiohttp import ClientWebSocketResponse

from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Role, State
from ritmelli.kernel.command import Registry
from ritmelli.kernel.contract import contract
from ritmelli.kernel.keeper import Keeper
from ritmelli.kernel.keeper_test import started
from ritmelli.kernel.remote_test import Bump
from ritmelli.ports.session.child import PACK_S
from ritmelli.ports.session.child_test import SKIP, Bench, between, until
from ritmelli.ports.session.commands import REPLIES_WAITING, Commands
from ritmelli.ports.session.cut_test import queued

WAIT_S = PACK_S / REPLIES_WAITING


def test_100_waits_between_commands() -> None:
    async def talk() -> None:
        loop: Any = asyncio.get_running_loop()
        print(type(loop).__name__, "step of the clock", loop._clock_resolution)
        for busy in (False, True):
            over = False

            async def spin() -> None:
                while not over:
                    await asyncio.sleep(0)

            spins = asyncio.create_task(spin()) if busy else None
            began = time.perf_counter()
            for _ in range(100):
                await asyncio.sleep(WAIT_S)
            took = time.perf_counter() - began
            over = True
            if spins:
                await spins
            print(f"100 waits of {WAIT_S} s, busy loop {busy}: {took * 1000:.1f} ms")

    asyncio.run(talk())


@pytest.mark.timeout(30)
def test_120_commands_while_a_snapshot_is_packed(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    draw = random.Random(7)
    titles = [f"{draw.getrandbits(4400):x}" for _ in range(1001)]
    registry = Registry({"skip": Bump, "pause": Bump}, (PlaybackState, QueueState), {})
    full = State().put(PlaybackState()).put(QueueState((*queued(titles),)))
    given = started(request, Keeper(registry, {}, full)), contract(registry)
    sends, takes = ClientWebSocketResponse.send_str, Commands.take
    packing, most, packs, taken = asyncio.Event(), [0], list[str](), list[float]()

    async def send_str(socket: Any, text: str, compress: int | None = None) -> None:
        big = '"type": "state"' in text[:40]
        if big:
            packing.set()
        began = time.perf_counter()
        await sends(socket, text, compress)
        if big:
            packs.append(f"{len(text)} in {(time.perf_counter() - began) * 1000:.1f} ms")

    def take(commands: Any, message: Any) -> None:
        taken.append(time.perf_counter())
        try:
            takes(commands, message)
        finally:
            most[0] = max(most[0], commands._waiting)

    async def said(bench: Bench) -> None:
        heard = await bench.heard(3)
        packing.clear()
        given[0].submit("pause", {}, Role.REMOTE, "one")
        await packing.wait()
        await bench.ask(*(SKIP | {"id": f"n{n}"} for n in range(120)))
        await until(lambda: bench.ended.done() or sum("ok" in m for m in heard) == 120)
        spent = (taken[-1] - taken[0]) * 1000
        print(f"{len(taken)} commands taken in {spent:.1f} ms, {most[0]} waited at once")
        print("snapshots packed:", packs, "the link is over:", bench.ended.done())
        assert not bench.ended.done(), "the link dropped"
        bench.left.put_nowait("host_ended")
        await bench.ended

    monkeypatch.setattr(ClientWebSocketResponse, "send_str", send_str)
    monkeypatch.setattr(Commands, "take", take)
    between(request, said, given)
