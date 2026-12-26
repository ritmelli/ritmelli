import asyncio
import json
import mmap
import sys
import time
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pytest

import ritmelli
from ritmelli.audio.ring import Layout, target_of
from ritmelli.ports.process.child import Child, open_child
from ritmelli.ports.session.local_app_test import TOKEN, by_token, planted
from ritmelli.ports.session.relay_test import (
    FROM_PC,
    FROM_SERVER,
    HELLO,
    LIMITS,
    Relay,
)
from ritmelli.ports.shared_memory.run import tick_ms
from ritmelli.ports.voice_changer.child_serve_test import LAYOUT
from ritmelli.transports.http_local_test import Client, served

WAIT_S = 15
QUIET_S = 1.5
LOUD = 8192
CHILD = "import sys; from ritmelli.ports.session import child; sys.exit(child.main([]))"
windows = pytest.mark.skipif(sys.platform != "win32", reason="Windows shared memory")
pytestmark = [windows, pytest.mark.timeout(4 * WAIT_S)]


class Mic(NamedTuple):
    """It hears one level all the time, so a sample tells which microphone it is of."""

    guid: str
    rate: int
    level: float


FIRST = Mic("{0A1B-F1}", 48000, 0.5)
FIRST_WHILE_MUTED = FIRST._replace(level=-0.5)
SECOND = Mic("{7E1F-D4}", 44100, -0.5)
MUTED_LATER = Mic("{3C95-A2}", 48000, -0.5)
MUTES = {
    target_of(mic.guid): mic is MUTED_LATER for mic in (FIRST, SECOND, MUTED_LATER)
}
WITH_MUTES = (
    "from ritmelli.ports.win_volume.run import MicMute;"
    " read = lambda first, then: lambda: next(first, then);"
    f" reads = {{mic: read(iter([False]), then) for mic, then in {MUTES}.items()}};"
    f" MicMute.of = lambda self, target: reads.get(target); {CHILD}"
)


class Pc:
    """Plays the app and the filter of a PC on a test ring."""

    def __init__(self, layout: Layout, mic: Mic, permission: int) -> None:
        made = mmap.mmap(-1, layout.size, tagname=layout.map)
        self.ring = np.frombuffer(made, layout.ring)
        self.ring["magia"], self.ring["versao"] = layout.magic, layout.version
        self.mic, self.permission = mic, permission

    async def play(self) -> None:
        ring, before = self.ring, time.perf_counter()
        while True:
            now, reader = time.perf_counter(), ring["leitor"][:, 0]
            ring["pista_reservado"] = self.permission
            ring["alvo"] = reader["ep"] = target_of(self.mic.guid)
            ring["voz_dono"] = reader["dono"] = ring["alvo"]
            ring["voz_taxa"] = self.mic.rate
            start = int(ring["voz_escrito"][0])
            end = start + round((now - before) * self.mic.rate)
            ring["voz"][0, np.arange(start, end) % ring["voz"].size] = self.mic.level
            ring["voz_escrito"], before = end, now
            ring["batida_app"] = ring["voz_batida"] = reader["batida"] = tick_ms()
            await asyncio.sleep(0.01)


def told(relay: Relay) -> list[str]:
    """The kind of each audio frame, and after a sound the sign of its loud samples."""
    said: list[str] = []
    for frame in relay.frames:
        said.append(frame[:4].decode())
        if said[-1] == "PCM ":
            sound = np.frombuffer(frame, "<i2", offset=18)
            said += ["+"] * bool((sound > LOUD).any())
            said += ["-"] * bool((sound < -LOUD).any())
    return said


def clock(relay: Relay) -> float:
    times = [frame[8:] for frame in relay.frames if frame.startswith(b"TIME")]
    return int.from_bytes(times[-1], "little") / LIMITS["audio_rate"]


async def until(seen: Callable[[], bool]) -> None:
    async with asyncio.timeout(WAIT_S):
        while not seen():
            await asyncio.sleep(0.01)


async def quiet(relay: Relay) -> None:
    """Longer than the voice takes to come back, on the clock the child itself sends."""
    began = clock(relay)
    await until(lambda: clock(relay) > began + QUIET_S)


type Talk = Callable[[Relay, Child, list[str | None]], Awaitable[None]]


class Asked(NamedTuple):
    request: pytest.FixtureRequest
    abi: Path
    layout: Layout

    def session(self, program: str, pc: Pc | None, talk: Talk) -> None:
        """One session with its voice on, from its first line to the stop."""

        async def through(app: Client) -> None:
            relay = Relay()
            async with relay, asyncio.TaskGroup() as running:
                playing = running.create_task(pc.play()) if pc else None
                said: list[str | None] = []
                argv = [sys.executable, "-c", program]
                child = open_child(argv, said.append, print, None)
                setup = {
                    "relay": str(relay.make_url("/").origin()),
                    "app": HELLO["app"],
                    "port": app.port,
                    "remote": TOKEN,
                    "abi": str(self.abi),
                    "invite": HELLO["invite"],
                    "voice": True,
                }
                try:
                    child.send(json.dumps(setup))
                    await until(lambda: "TIME" in told(relay))
                    opened = FROM_SERVER["the microphone is open in the call"]
                    await relay.open[0][0].send_json(opened)
                    await talk(relay, child, said)
                    child.send("stop")
                    assert await asyncio.to_thread(child.wait, WAIT_S) == 0
                finally:
                    child.kill()
                if playing:
                    playing.cancel()
                assert relay.messages[-1] == FROM_PC["the person pressed stop"]

        served(planted(self.request), by_token, through)


@pytest.fixture
def asked(
    request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Asked:
    monkeypatch.setenv("PYTHONPATH", str(Path(ritmelli.__file__).parents[1]))
    data = json.loads(LAYOUT.read_text("utf-8"))
    data["map"] = f"Local\\RitmelliTestSession-{uuid.uuid4().hex}"
    copied = tmp_path / LAYOUT.name
    copied.write_text(json.dumps(data), "utf-8")
    return Asked(request, tmp_path, Layout.parse(copied.read_text("utf-8")))


def test_the_voice_reaches_the_relay_only_while_the_app_permits_it(
    asked: Asked,
) -> None:
    pc = Pc(asked.layout, FIRST_WHILE_MUTED, 0)

    async def talk(relay: Relay, _: object, said: list[str | None]) -> None:
        await quiet(relay)
        await until(lambda: "voice closed" in said)
        assert "PCM " not in told(relay)
        pc.mic, pc.permission = FIRST, 7
        await until(lambda: "+" in told(relay))
        pc.mic, pc.permission = FIRST_WHILE_MUTED, 0
        await quiet(relay)
        assert "-" not in told(relay)

    asked.session(WITH_MUTES, pc, talk)


def test_another_microphone_starts_after_one_part_and_nothing_of_the_old_one(
    asked: Asked,
) -> None:
    pc = Pc(asked.layout, FIRST, 1)

    async def talk(relay: Relay, child: Child, _: object) -> None:
        await until(lambda: "+" in told(relay))
        child.send("voice off")
        await until(lambda: relay.audio is not None and relay.audio[0].closed)
        relay.frames.clear()
        child.send("voice on")
        await until(lambda: "+" in told(relay))
        pc.mic, pc.permission = SECOND, 2
        await until(lambda: told(relay).count("-") > 40)
        heard = "".join(told(relay)).partition("+")[2]
        before, _, after = heard.partition("PART")
        assert "-" not in before
        assert "+" not in after
        assert "PART" not in after.partition("-")[0]

    asked.session(WITH_MUTES, pc, talk)


def test_a_microphone_that_windows_mutes_after_the_first_read_lets_no_voice_leave(
    asked: Asked,
) -> None:
    pc = Pc(asked.layout, FIRST, 1)

    async def talk(relay: Relay, _: object, said: list[str | None]) -> None:
        await until(lambda: "+" in told(relay))
        pc.mic, pc.permission = MUTED_LATER, 2
        await quiet(relay)
        await until(lambda: "voice windows_mute" in said)
        assert "-" not in told(relay)

    asked.session(WITH_MUTES, pc, talk)


@pytest.mark.parametrize(("ring", "why"), [(False, "no_filter"), (True, "unknown_mic")])
def test_with_no_ring_or_with_a_microphone_windows_does_not_know_no_voice_leaves(
    asked: Asked, ring: bool, why: str
) -> None:
    async def talk(relay: Relay, _: object, said: list[str | None]) -> None:
        await quiet(relay)
        await until(lambda: f"voice {why}" in said)
        assert "PCM " not in told(relay)

    asked.session(CHILD, Pc(asked.layout, FIRST, 1) if ring else None, talk)
