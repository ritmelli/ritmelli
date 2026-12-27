"""Closes the server of the app while clients connect to it without a pause, each time with a journal of its own, and counts the faults that the journal keeps."""

import asyncio
import collections
import json
import random
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

from aiohttp import web

from ritmelli.diagnostics import uncaught
from ritmelli.diagnostics.journal import journal
from ritmelli.transports import run

ROUNDS = int(sys.argv[1])
MODE = sys.argv[2] if len(sys.argv) > 2 else ""


def breaks() -> None:
    raise AssertionError("another error as the server closes")


async def planted(_app: web.Application) -> None:
    if MODE == "logged":
        asyncio.get_running_loop().call_soon(breaks)
    if MODE == "raised":
        breaks()


async def hello(_request: web.Request) -> web.Response:
    return web.Response(text="ok")


def closed_once(logs: Path) -> tuple[float, list[dict]]:
    made = web.Application()
    made.router.add_get("/", hello)
    made.on_cleanup.append(planted)
    runner = web.AppRunner(made, shutdown_timeout=run.REPLY_WAIT)
    loop = asyncio.new_event_loop()
    loop.set_debug(sys.platform != "win32" and MODE != "no-debug")  # Outside Windows, asyncio tells of a late page only in this mode.
    port = loop.run_until_complete(run._opened(runner, 0))
    closing = loop.create_future()
    stop = threading.Event()

    def client() -> None:
        while not stop.is_set():
            with socket.socket() as one:
                one.settimeout(0.2)
                try:
                    one.connect(("127.0.0.1", port))
                    one.sendall(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
                except OSError:
                    pass

    clients = [threading.Thread(target=client, daemon=True) for _ in range(4)]
    with journal(logs, {}), uncaught.heard():
        server = threading.Thread(target=loop.run_until_complete, args=(run._closed(runner, closing),))
        server.start()
        for each in clients:
            each.start()
        time.sleep(random.uniform(0.02, 0.06))
        asked = time.monotonic()
        loop.call_soon_threadsafe(closing.set_result, None)
        server.join()
        took = time.monotonic() - asked
        stop.set()
        for each in clients:
            each.join()
        loop.close()
    told = [json.loads(line) for line in (logs / "diagnostics.jsonl").read_text("utf-8").splitlines()]
    return took, [each for each in told if each["kind"] == "fault"]


faults: collections.Counter[str] = collections.Counter()
opened, times = 0, []
with tempfile.TemporaryDirectory() as folder:
    for number in range(ROUNDS):
        took, kept = closed_once(Path(folder) / str(number))
        times.append(took)
        opened += any(each["opens"] for each in kept)
        faults.update({f"{each['where']} {each['fault']['type']} in {last['function']} of {last['file']}, opens {each['opens']}" for each in kept for last in each["fault"]["frames"][-1:]})
times.sort()
print(f"{sys.platform}, Python {sys.version.split()[0]}: {ROUNDS} closes, {opened} with a fault that opens a report")
for name, count in sorted(faults.items()):
    print(f"  in {count} closes: {name}")
print(f"  time to close: median {times[len(times) // 2] * 1000:.1f} ms, longest {times[-1] * 1000:.1f} ms")
