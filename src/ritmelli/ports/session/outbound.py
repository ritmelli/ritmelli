import asyncio
import ssl
from contextlib import suppress
from types import SimpleNamespace

import aiohttp
from aiohttp import WSMsgType


class Socket(aiohttp.ClientWebSocketResponse):
    async def queued_goodbye(self) -> int | None:
        """A blocked close write can leave the peer's goodbye in aiohttp's queue."""
        code = None
        with suppress(Exception):
            async with asyncio.timeout(0):
                while (msg := await self._reader.read()).type != WSMsgType.CLOSE:
                    pass
                code = msg.data
        return code


async def _refuse(
    _session: aiohttp.ClientSession,
    _context: SimpleNamespace,
    answered: aiohttp.TraceRequestRedirectParams,
    /,
) -> None:
    status = answered.response.status
    raise aiohttp.ClientError(f"the relay answered {status}, a redirect")


class Outbound:
    """The way out of this PC to the relay, over the `tls` it was given."""

    def __init__(self, tls: ssl.SSLContext) -> None:
        self._tls = tls

    def opened(self) -> aiohttp.ClientSession:
        """A redirect raises before the address it names is asked: it could name the
        app on 127.0.0.1, where a request of this PC has the role `pc`."""
        refusing = aiohttp.TraceConfig()
        refusing.on_request_redirect.append(_refuse)
        return aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(ssl=self._tls),
            trace_configs=[refusing],
            ws_response_class=Socket,
        )
