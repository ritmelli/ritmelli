import asyncio
import multiprocessing
import os
import sys
import time
from contextlib import suppress

from aiohttp import ClientSession, web

from ritmelli.ports.session.from_server import Refused
from ritmelli.ports.session.link import Link
from ritmelli.ports.session.relay_test import FROM_SERVER

STATE = {"type": "state", "rev": 1, "state": {"x": "y" * 3000}}


async def served(request: web.Request) -> web.WebSocketResponse:
    how = request.match_info["how"]
    socket = web.WebSocketResponse(compress=True)
    await socket.prepare(request)
    await socket.receive()
    await socket.send_json(FROM_SERVER["welcome"])
    await asyncio.sleep(0.02)
    if "ping" in how:
        await socket.ping()
    if "end" in how:
        await socket.send_json(FROM_SERVER["nobody used it"])
    await socket._writer.close(1000 if "end" in how else 4401)
    request.transport.abort() if "abort" in how else request.transport.close()
    return socket


def serve(ports: multiprocessing.Queue) -> None:
    async def main() -> None:
        app = web.Application()
        app.router.add_get("/{how}/session/v1/link", served)
        runner = web.AppRunner(app)
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        ports.put(runner.addresses[0][1])
        await asyncio.Event().wait()

    asyncio.run(main())


def spin() -> None:
    while True:
        pass


async def lost(relay: str, pause: float) -> bool:
    async def write() -> None:
        with suppress(OSError):
            while True:
                if pause:
                    time.sleep(pause)
                await link.say(STATE)
                await asyncio.sleep(0)

    async with ClientSession() as session:
        link = Link(relay, "1.2.0", session)
        await link.open(invite="A", resume=None)
        writer = asyncio.ensure_future(write())
        dropped = False
        try:
            async for _ in link.messages():
                pass
        except Refused:
            pass
        except OSError:
            dropped = True
        await link.close(1000)
        await writer
        return dropped


async def main(port: int) -> None:
    for pause in (0, 0.002, 0.005):
        gone = 0
        for how in ("end", "end-abort", "ping-end", "4401"):
            for _ in range(100):
                gone += await lost(f"http://127.0.0.1:{port}/{how}", pause)
        print(f"{pause * 1000:.0f} ms before each write: {gone} of 400 lost the reason")


if __name__ == "__main__":
    ports = multiprocessing.Queue()
    others = [multiprocessing.Process(target=serve, args=(ports,), daemon=True)]
    if "busy" in sys.argv:
        busy = range(2 * os.cpu_count())
        others += [multiprocessing.Process(target=spin, daemon=True) for _ in busy]
    for each in others:
        each.start()
    asyncio.run(main(ports.get()))
