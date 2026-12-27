"""Throwaway: what the scenarios of the link meet on Windows. It prints tables and fails nothing."""
import asyncio, json, subprocess, sys, time, traceback
from collections import Counter
from pathlib import Path
from socket import SHUT_RDWR

import conftest
import pytest
from aiohttp import ClientSession, web
from aiohttp.test_utils import RawTestServer

from ritmelli.ports.session import link_test
from ritmelli.ports.session.from_server import Refused
from ritmelli.ports.session.link import Link

WELCOME, LATER, PING = link_test.WELCOME, link_test.LATER, link_test.PING
END = b'{"type": "end", "reason": "idle"}'
FRAMES = {"close 4401": b"\x88\x02" + (4401).to_bytes(2), "an end": b"\x81" + bytes([len(END)]) + END}
FRAMES |= {f"2 pings, {name}": PING * 2 + frame for name, frame in [*FRAMES.items()]}


async def out(wire):
    while wire.get_write_buffer_size():
        await asyncio.sleep(0)


class Cuts(RawTestServer):
    def __init__(self, frame, where, way):
        super().__init__(self.served)
        self.frame, self.where, self.way = frame, where, way
        self.go = asyncio.Event()

    async def served(self, asked):
        await (ws := web.WebSocketResponse(compress=True)).prepare(asked)
        wire, cut = asked.transport, self.way.split(", ")
        if self.where == "up":
            await ws.receive()
            await ws.send_str(WELCOME)
            await self.go.wait()
        if "frame out first" in cut:
            await out(wire)
        wire.write(self.frame)
        if "waits till it is out" in cut:
            await out(wire)
        if "waits 50 ms" in cut:
            await asyncio.sleep(0.05)
        wire.abort() if "abort" in cut else wire.close() if "close" in cut else wire.get_extra_info("socket").shutdown(SHUT_RDWR)
        async for _ in ws:
            pass
        return ws


async def one(frame, where, way, says):
    async with Cuts(frame, where, way) as relay, ClientSession() as session:
        link, said = Link(str(relay.make_url("")), "1.2.0", session), "read"
        try:
            await link.open(invite="A", resume=None)
            relay.go.set()
            if says:
                try:
                    while True:
                        await asyncio.gather(link.say(LATER), link.say(LATER))
                except OSError:
                    pass
            async for _ in link.messages():
                pass
        except Refused as over:
            said = f"read ({over.reason})"
        except OSError as error:
            said = f"LOST, {type(error).__name__} from {type(error.__cause__).__name__}"
        await link.close(1000)
        return said


def test_the_last_frame_before_a_cut():
    async def table():
        for where, says in (("open", False), ("up", True), ("up", False)):
            for way in ("shutdown at once", "frame out first, shutdown", "waits till it is out, shutdown", "waits 50 ms, shutdown", "abort", "waits till it is out, abort", "close"):
                for name, frame in FRAMES.items():
                    seen = Counter([await one(frame, where, way, says) for _ in range(20)])
                    conftest.TOLD.append(f"{where:5}{'the PC says ' if says else ''}| {way} | {name}: {dict(seen)}")
    limit, conftest.STUCK_S = conftest.STUCK_S, 55.0
    try:
        asyncio.run(table())
    finally:
        conftest.STUCK_S = limit


def test_turns_of_the_loop_a_round_trip_takes():
    async def main():
        async def echo(reader, writer):
            while data := await reader.read(99):
                writer.write(data)
        server = await asyncio.start_server(echo, "127.0.0.1", 0)
        reader, writer = await asyncio.open_connection(*server.sockets[0].getsockname())
        turns, took = [], []
        for _ in range(500):
            start, n = time.perf_counter(), 0
            writer.write(b"x")
            got = asyncio.ensure_future(reader.read(1))
            while not got.done():
                await asyncio.sleep(0)
                n += 1
            turns.append(n); took.append(time.perf_counter() - start)
        writer.close(); server.close()
        turns.sort(); took.sort()
        conftest.TOLD.append(f"a round trip on 127.0.0.1, turns of the loop: half {turns[250]}, 9 in 10 {turns[450]}, most {turns[-1]}; ms: half {took[250]*1e3:.2f}, most {took[-1]*1e3:.2f}")
    asyncio.run(main())


@pytest.mark.parametrize("turns", ["100", "400", "2000", "2 real ms"])
def test_the_silent_relay_with_more_turns(turns, monkeypatch):
    source = Path(link_test.__file__).read_text("utf-8")
    assert source.count("for _ in range(100):") == 1
    old = "for _ in range(100):"
    source = source.replace(old, "until = __import__('time').perf_counter() + 0.002\n            while __import__('time').perf_counter() < until:" if "ms" in turns else f"for _ in range({turns}):")
    space = {"__name__": "tried"}
    exec(compile(source, link_test.__file__, "exec"), space)
    for _ in range(2):
        start = time.monotonic()
        try:
            with monkeypatch.context() as patch:
                space["test_each_wait_for_a_silent_relay_ends"](patch)
            said = "passes"
        except BaseException as error:
            while error.__context__:
                error = error.__context__
            said = f"{type(error).__name__} {str(error)[:120]!r} at {[f.lineno for f in traceback.extract_tb(error.__traceback__) if 'link_test' in f.filename]}"
        conftest.TOLD.append(f"the silent relay with {turns} turns: {said}, in {time.monotonic() - start:.1f} s")


@pytest.mark.timeout(200)
def test_a_relay_in_another_process():
    script = Path(__file__).with_name("race_on_windows.py")
    done = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, timeout=170)
    conftest.TOLD.extend(["race.py: " + line for line in (done.stdout + done.stderr[-1500:]).splitlines()])
