"""Item 9: with the logs on, the home network fails twice and then opens. home.py <folder>"""

import asyncio
import json
import logging
import os
import re
import socket
import subprocess
import sys
import time
import traceback
from pathlib import Path

from aiohttp import ClientSession, web

from ritmelli.transports import run

STAMP = r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d"
SAID = "home network: failed, trying again"
ADDRESS = "127.0.0.1"
tries: list[float] = []
raised: list[Exception] = []
posted: list[object] = []
loggers: list[str] = []
real_site = run.home_site


async def failing(runner: web.AppRunner, address: str, port: int, /) -> run.Home:
    tries.append(time.monotonic())
    if len(tries) <= 2:
        raised.append(RuntimeError(f"planted failure {len(tries)}"))
        raise raised[-1]
    return await real_site(runner, address, port)


def heard(record: logging.LogRecord) -> bool:
    loggers.append(record.name)
    return True


async def answer(_request: web.Request) -> web.Response:
    return web.Response(text="home")


async def going(port: int) -> dict[str, object]:
    site = web.Application()
    site.router.add_get("/{tail:.*}", answer)
    runner = web.AppRunner(site)
    await runner.setup()
    loop = asyncio.get_running_loop()
    served = run.Served(port, set(), runner, loop, loop.stop, posted.append)
    watch = asyncio.create_task(run.at_home(served))
    begun = loop.time()
    while not posted and not watch.done() and loop.time() - begun < 20:
        await asyncio.sleep(0.05)
    page = ""
    if posted:
        async with ClientSession() as client, client.get(posted[0].url) as got:
            page = await got.text()
    await asyncio.wait({watch}, timeout=run.HOME_EVERY + 1)
    ended = repr(watch.exception()) if watch.done() else ""
    watch.cancel()
    await runner.cleanup()
    return {
        "gaps": [round(b - a, 2) for a, b in zip(tries, tries[1:], strict=False)],
        "tries": len(tries),
        "urls": [each.url for each in posted],
        "hosts": sorted(served.hosts),
        "page": page,
        "ended": ended,
        "loggers": loggers,
        "stack": "".join(traceback.format_exception(raised[0])),
    }


def child(logs: Path, port: int) -> None:
    run.home_address = lambda: ADDRESS
    run.home_site = failing
    logging.getLogger("home").addFilter(heard)
    run.logged(logs)
    told = asyncio.run(going(port))
    os.write(1, json.dumps(told).encode())


def main(logs: Path) -> int:
    with socket.create_server((ADDRESS, 0)) as free:
        port = free.getsockname()[1]
    ran = subprocess.run(
        [sys.executable, __file__, str(logs), str(port)], stdout=subprocess.PIPE, timeout=60
    )
    told = json.loads(ran.stdout)
    data = (logs / "run.err").read_bytes().decode()
    print(data, end="")
    print({name: value for name, value in told.items() if name != "stack"})
    lines = data.split(os.linesep)
    wrong: list[str] = []
    if ran.returncode:
        wrong.append(f"the script exited with {ran.returncode}")
    if lines.pop():
        wrong.append("run.err ends in a cut line")
    if bad := [line for line in lines if not re.match(rf"{STAMP}( |$)", line)]:
        wrong.append(f"{len(bad)} lines have no time, the first {bad[0]!r}")
    text = "".join(f"{line[26:]}\n" for line in lines)
    if (stacks := text.count("Traceback (most recent call last):")) != 1:
        wrong.append(f"{stacks} stacks in run.err, not one")
    if text != f"{SAID}\n{told['stack']}":
        wrong.append("run.err is not the line of the logger and the first stack, whole")
    if told["loggers"] != ["home"]:
        wrong.append(f"the records of the logger home: {told['loggers']}")
    if told["ended"]:
        wrong.append(f"at_home ended with {told['ended']}")
    if told["tries"] != 3 or told["page"] != "home":
        wrong.append(f"{told['tries']} tries, and the page answered {told['page']!r}")
    if told["urls"] != [f"http://{ADDRESS}:{port}{run.PAGE}"]:
        wrong.append(f"the addresses shown: {told['urls']}")
    if told["hosts"] != [f"{ADDRESS}:{port}"]:
        wrong.append(f"the hosts allowed: {told['hosts']}")
    if (logs / "run.log").read_bytes():
        wrong.append("run.log is not empty")
    for each in wrong:
        print(f"WRONG: {each}")
    print(f"{len(lines)} lines in run.err, {stacks} stack")
    print("ITEM 9 FAILS" if wrong else "ITEM 9 PASSES")
    return 1 if wrong else 0


if len(sys.argv) > 2:
    child(Path(sys.argv[1]), int(sys.argv[2]))
else:
    sys.exit(main(Path(sys.argv[1])))
