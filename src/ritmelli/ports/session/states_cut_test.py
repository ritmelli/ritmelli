import asyncio
import json
from unittest.mock import Mock

import pytest

from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.ports.session.states import UNOPENED_BYTES
from ritmelli.ports.session.states_test import TICK, Session, message, snapshot

MIB = 1024 * 1024
HUGE = "\u6b4c" * 400


def queued(*entries: Entry) -> str:
    playing = PlaybackState(track=Track("mock:now", HUGE), status="playing")
    return snapshot(7, playing, QueueState(items=entries))


def padded(size: int) -> str:
    """A message of this many bytes, with two entries in the queue."""
    first = Entry("q1", "mock:one", "One")
    bare = len(message(queued(first, Entry("q2", "mock:two", ""))))
    return queued(first, Entry("q2", "mock:two", "x" * (size - bare)))


def sent(raw: str) -> str:
    session = Session()

    async def once() -> None:
        async with session.linked():
            session.states.heard(raw)
            await session.passes(TICK)

    asyncio.run(once())
    [(_, text)] = session.sent
    return text


def test_a_queue_of_1001_entries_goes_out_with_the_first_1000() -> None:
    entries = [Entry(f"q{n}", f"mock:{n}", f"Track {n}") for n in range(1001)]
    assert sent(queued(*entries)) == message(queued(*entries[:1000]))


def test_1000_entries_with_huge_titles_go_out_as_many_as_fit_in_1_mib() -> None:
    entries = [Entry(f"q{n}", f"mock:{n}", HUGE) for n in range(1000)]
    text = sent(queued(*entries))
    fit = len(json.loads(text)["state"]["queue"]["items"])
    assert text == message(queued(*entries[:fit]))
    one_more = message(queued(*entries[: fit + 1]))
    assert len(text.encode()) < MIB <= len(one_more.encode())


def test_a_message_of_1_mib_loses_an_entry_and_one_a_byte_shorter_goes_whole() -> None:
    longest = padded(MIB - 1)
    assert sent(longest) == message(longest)
    assert sent(padded(MIB)) == message(queued(Entry("q1", "mock:one", "One")))


@pytest.mark.parametrize(
    ("size", "opened"),
    [(99_000, False), (int(UNOPENED_BYTES), False), (int(UNOPENED_BYTES) + 1, True)],
)
def test_only_a_message_past_unopened_bytes_is_opened_and_no_byte_changes(
    monkeypatch: pytest.MonkeyPatch, size: int, opened: bool
) -> None:
    raw, loads = padded(size), Mock(wraps=json.loads)
    monkeypatch.setattr(json, "loads", loads)
    assert (sent(raw), loads.called) == (message(raw), opened)
