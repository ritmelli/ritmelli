"""The fake relay the tests of a session share, over TLS, for session.ps1 to drive.

    session_relay.py <port> <certificate> <key>
        serves until it is killed

POST /control/<what> drives it: invite makes an invite, say sends the app the body, down
cuts the link and refuses each request of the app until up, and seen changes nothing.
Each answers the path of every request of the app and every message of it, in order, and
the newest invite and resume.
"""

import asyncio
import ssl
import sys
from secrets import token_urlsafe

from aiohttp import web
from aiohttp.typedefs import Handler

from ritmelli.ports.session.relay_test import Relay

CONTROL = "/control/"


class Driven(Relay):
    def __init__(self) -> None:
        super().__init__()
        self.app.middlewares.append(self.counted)
        controls = "{what:invite|say|down|up|seen}"
        self.app.router.add_post(f"{CONTROL}{controls}", self.controlled)
        self.paths: list[str] = []
        self.invite = ""
        self.up = True

    @web.middleware
    async def counted(
        self, request: web.Request, handler: Handler
    ) -> web.StreamResponse:
        """Counts a request to any address, also to one the relay does not have."""
        if not request.path.startswith(CONTROL):
            self.paths.append(request.path)
            if not self.up:
                raise web.HTTPServiceUnavailable
        return await handler(request)

    async def controlled(self, request: web.Request) -> web.Response:
        match request.match_info["what"]:
            case "invite":
                self.invite = token_urlsafe()
                self.live["invite", self.invite] = ""
            case "say":
                await self.open[-1][0].send_json(await request.json())
            case "down":
                self.up = False
                self.open[-1][1].abort()
            case "up":
                self.up = True
            case _:
                pass
        told = {"paths": self.paths, "messages": self.messages}
        return web.json_response(told | {"invite": self.invite, "resume": self.resume})


async def serve(port: int, certificate: str, key: str) -> None:
    tls = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    tls.load_cert_chain(certificate, key)
    relay = Driven()
    relay.port = port
    await relay.start_server(ssl=tls)
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(serve(int(sys.argv[1]), *sys.argv[2:]))
