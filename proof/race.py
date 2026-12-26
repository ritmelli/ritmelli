"""Forces the race on the server code of the tree in PYTHONPATH: clients connect without a pause while _closed runs. Counts what asyncio logs, and checks that another error in the same moment is still heard."""

import asyncio
import logging
import random
import socket
import threading
import traceback
from collections import Counter

from aiohttp import web

from ritmelli.transports import run

ROUNDS = 150
seen: Counter[str] = Counter()
stacks: dict[str, str] = {}


class Ear(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        error = record.exc_info[1] if record.exc_info else None
        name = type(error).__name__ if error else record.getMessage()[:80]
        seen[name] += 1
        if error:
            stacks.setdefault(name, "".join(traceback.format_exception(error)))


def broken() -> None:
    raise ValueError("another error as the server closes")


async def hello(_request: web.Request) -> web.Response:
    return web.Response(text="ok")


def one_round() -> bool:
    before = seen["AssertionError"]
    made = web.Application()
    made.router.add_get("/", hello)
    runner = web.AppRunner(made, shutdown_timeout=0.1)
    loop = asyncio.new_event_loop()
    port = loop.run_until_complete(run._opened(runner, 0))
    closing: asyncio.Future[None] = loop.create_future()
    stop = threading.Event()

    def client() -> None:
        while not stop.is_set():
            with socket.socket() as one:
                one.settimeout(0.2)
                try:
                    one.connect(("127.0.0.1", port))
                    one.sendall(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
                except OSError:
                    return

    clients = [threading.Thread(target=client, daemon=True) for _ in range(4)]
    for each in clients:
        each.start()

    def close() -> None:
        closing.set_result(None)
        loop.call_later(0.02, broken)

    loop.call_later(random.uniform(0.02, 0.06), close)
    loop.run_until_complete(run._closed(runner, closing))
    stop.set()
    for each in clients:
        each.join()
    loop.close()
    return seen["AssertionError"] > before


logging.getLogger("asyncio").addHandler(Ear())
logging.getLogger("asyncio").propagate = False
hit = sum(one_round() for _ in range(ROUNDS))
print(f"RACE rounds {ROUNDS}, with an AssertionError {hit}, all that asyncio logged {dict(seen)}")
for name, text in stacks.items():
    print(f"RACE STACK {name}\n{text}")
