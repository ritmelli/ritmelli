import asyncio
import json
from collections import Counter
from unittest.mock import patch

import pytest
from aiohttp.http import WebSocketWriter as Writer

from ritmelli.ports.session import relay_test
from ritmelli.ports.session.link_test import ByHand, Dial, framed, greeted, opened, played


@pytest.mark.parametrize("waits", [False, True])
def test_what_becomes_of_a_hello_behind_an_end(waits: bool) -> None:
    told: Counter[object] = Counter()
    was = Writer.send_frame

    async def seen(
        writer: Writer, message: bytes, opcode: int, compress: int | None = None
    ) -> None:
        turns = 0
        while waits and writer.use_mask and not writer.transport.is_closing():
            turns += 1
            await asyncio.sleep(0)
        closing = writer.transport.is_closing()
        way = "sent"
        try:
            await was(writer, message, opcode, compress)
        except ConnectionError as error:
            way = type(error).__name__
            raise
        finally:
            if writer.use_mask:
                told[int(opcode), f"closing={closing}", way, f"turns={turns}"] += 1

    async def said(relay: ByHand, dial: Dial) -> None:
        end = next(m for m in relay_test.FROM_SERVER.values() if m["type"] == "end")
        relay.first = framed(9, b"") + framed(1, json.dumps(end).encode())
        for _ in range(50):
            opening = opened(link := dial())
            await greeted(relay)
            [got] = await asyncio.gather(opening, return_exceptions=True)
            told[type(got).__name__, getattr(got, "reason", None)] += 1
            await link.end("host_ended")

    with patch.object(Writer, "send_frame", seen):
        played(ByHand, said)
    pytest.fail(f"MEASURED waits={waits}: {dict(told)}")
