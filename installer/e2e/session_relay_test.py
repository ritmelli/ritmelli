import asyncio
import ssl
import subprocess
import sys
from pathlib import Path
from typing import Any

import aiohttp
import pytest
import session_relay
from aiohttp.test_utils import unused_port

from ritmelli.features.session.offer_session import INVITE as OFFERED
from ritmelli.ports.session import relay_test
from ritmelli.ports.session.relay_test import CAPS, FROM_PC, INVITE, LINK

ELSEWHERE = "/Elsewhere/in-more-than-one-part?with=A%20query"
SAID = [each for each in FROM_PC.values() if each["type"] in ("state", "reply")]
STOPPED = FROM_PC["the person pressed stop"]


async def told(pc: aiohttp.ClientSession, what: str, body: object = None) -> Any:
    async with pc.post(f"/control/{what}", json=body) as reply:
        return await reply.json()


async def linked(
    pc: aiohttp.ClientSession, hello: dict[str, Any]
) -> aiohttp.ClientWebSocketResponse:
    link = await pc.ws_connect(LINK)
    await link.send_json(hello)
    assert (await link.receive_json())["type"] == "welcome"
    await link.send_json(CAPS)
    assert await link.receive_json() == relay_test.MUTED
    return link


async def driven(pc: aiohttp.ClientSession) -> None:
    assert [*(await told(pc, "seen")).values()] == [[], [], "", ""]
    for wrong in ("/control/later", ELSEWHERE):
        with pytest.raises(aiohttp.ClientResponseError, match=r"^404"):
            await pc.post(wrong)
    assert [*(await told(pc, "seen")).values()] == [[ELSEWHERE], [], "", ""]
    made = [(await told(pc, "invite"))["invite"] for _ in range(2)]
    assert len({*filter(OFFERED.fullmatch, made), relay_test.HELLO["invite"]}) == 3

    hello = relay_test.HELLO | {"invite": made[0]}
    link = await linked(pc, hello)
    for each in relay_test.FROM_SERVER.values():
        await told(pc, "say", each)
        assert await link.receive_json() == each
    for each in SAID:
        await link.send_json(each)
    sent = [hello, CAPS, *SAID]
    while len((seen := await told(pc, "seen"))["messages"]) < len(sent):
        await asyncio.sleep(0.01)
    assert [*seen.values()][:3] == [[ELSEWHERE, LINK], sent, made[1]]

    await told(pc, "down")
    assert (await link.receive()).type is aiohttp.WSMsgType.CLOSED
    assert await told(pc, "seen") == seen
    for path in (refused := [LINK, INVITE, LINK]):
        with pytest.raises(aiohttp.ClientResponseError, match=r"^503"):
            await (pc.post(path) if path == INVITE else pc.ws_connect(path))
    await told(pc, "up")
    again = relay_test.AGAIN | {"resume": seen["resume"]}
    link = await linked(pc, again)
    await link.send_json(STOPPED)
    await link.close()
    last = await told(pc, "seen")
    assert last["messages"] == [*sent, again, CAPS, STOPPED]
    assert last["paths"] == [ELSEWHERE, LINK, *refused, LINK]
    assert last["resume"] not in ("", seen["resume"])


@pytest.mark.timeout(40)
def test_the_relay_obeys_and_tells_all_the_app_did(tmp_path: Path) -> None:
    files = [str(tmp_path / "cert.pem"), str(tmp_path / "key.pem")]
    asked = "openssl req -x509 -newkey rsa:2048 -nodes -subj /CN=127.0.0.1 -addext"
    named = ["subjectAltName=IP:127.0.0.1", "-out", files[0], "-keyout", files[1]]
    subprocess.run([*asked.split(), *named], check=True, timeout=20)
    port = str(unused_port())

    async def talk() -> None:
        tls = aiohttp.TCPConnector(ssl=ssl.create_default_context(cafile=files[0]))
        async with aiohttp.ClientSession(
            f"https://127.0.0.1:{port}", connector=tls, raise_for_status=True
        ) as pc:
            while relay.poll() is None:
                try:
                    return await driven(pc)
                except aiohttp.ClientConnectorError:
                    await asyncio.sleep(0.05)
            pytest.fail(f"the relay exited with {relay.returncode}")

    argv = [sys.executable, session_relay.__file__, port, *files]
    with subprocess.Popen(argv) as relay:
        try:
            asyncio.run(talk())
        finally:
            relay.kill()
