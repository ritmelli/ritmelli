import asyncio
import json
from asyncio import sleep
from collections.abc import Callable, Mapping
from contextlib import suppress
from itertools import count

import aiohttp

from ritmelli.kernel import Constant, Role

REMOTE = "X-Ritmelli-Remote"
REQUEST_ID = "X-Ritmelli-Id"
BAD_TOKEN = 401
NO_LIMIT = aiohttp.ClientTimeout()
MAX_STATE_LINE = Constant(
    4 * 1024 * 1024,
    "bytes",
    why="The whole state comes in one line, and this holds a queue of some 10,000"
    " songs. A longer line would come again on each new try.",
)
RECONNECT_S = Constant(
    2.0,
    "s",
    why="An app that does not answer is not asked in a tight loop, and one that is"
    " back is heard soon.",
)
SENT_AGAIN_WITHIN = Constant(
    32,
    "commands",
    why="The app knows a command sent again by its id, but keeps only the last ids of"
    " the remote role. This stays well under that, for the commands this count does"
    " not see.",
)


class NotRemote(PermissionError):
    pass


class LocalApp:
    def __init__(
        self, port: int, token: str, heard: Callable[[str, str], None]
    ) -> None:
        self._heard = heard
        self._session = aiohttp.ClientSession(
            f"http://127.0.0.1:{port}", headers={REMOTE: token}
        )
        self._following: asyncio.Task[None] | None = None
        self._numbers = count()

    async def follow(self) -> None:
        self._following = asyncio.create_task(self._stay_connected())
        try:
            await self._following
        except asyncio.CancelledError:
            if not self._session.closed:
                raise

    async def post(
        self, name: str, args: Mapping[str, object], request_id: str
    ) -> dict[str, object]:
        number = next(self._numbers)
        try:
            return await self._sent(name, args, request_id)
        except aiohttp.ClientError:
            if next(self._numbers) - number > SENT_AGAIN_WITHIN:
                raise
            return await self._sent(name, args, request_id)

    async def close(self) -> None:
        if self._following is not None:
            self._following.cancel()
        await self._session.close()

    async def _sent(
        self, name: str, args: Mapping[str, object], request_id: str
    ) -> dict[str, object]:
        try:
            async with self._session.post(
                f"/api/command/{name}",
                json=args,
                headers={REQUEST_ID: request_id},
                allow_redirects=False,
            ) as response:
                return await response.json()
        except aiohttp.ClientResponseError as error:
            status = error.status
        raise RuntimeError(f"the app answered {name} with no JSON (status {status})")

    async def _stay_connected(self) -> None:
        while True:
            with suppress(aiohttp.ClientError):
                await self._stream()
            await sleep(RECONNECT_S)

    async def _stream(self) -> None:
        async with self._session.get(
            "/api/events", timeout=NO_LIMIT, allow_redirects=False
        ) as response:
            if response.status == BAD_TOKEN:
                raise NotRemote("the app refused the remote token")
            longest, said = int(MAX_STATE_LINE), dict[str, str]()
            while line := await response.content.readline(max_line_length=longest):
                field, _, value = line.decode().rstrip().partition(": ")
                said[field] = value
                if field == "data":
                    self._tell(said["event"], value)

    def _tell(self, event: str, raw: str) -> None:
        if event == "caps" and (role := json.loads(raw)["role"]) != Role.REMOTE.value:
            raise NotRemote(f"the app gave the role {role}")
        if event in ("caps", "state"):
            self._heard(event, raw)
