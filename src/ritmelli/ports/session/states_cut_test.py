import asyncio
import json
from unittest.mock import Mock

import pytest

from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.ports.session.states import UNOPENED_BYTES
from ritmelli.ports.session.states_test import TICK, Session, message, snapshot

MIB = 1024 * 1024
LETTER = "\u6b4c"
HUGE = LETTER * 400
ONE = Entry("q1", "mock:one", "One")
NOW = Track("mock:now", HUGE)


def queued(*entries: Entry, now: Track | None = NOW) -> str:
    playing = PlaybackState(track=now, status="playing")
    return snapshot(7, playing, QueueState(items=entries))


def padded(size: int, *first: Entry, now: Track = NOW) -> str:
    """A message of this many bytes: the title of its last entry fills it."""
    bare = len(message(queued(*first, Entry("last", "mock:last", ""), now=now)))
    letters, rest = divmod(size - bare, len(json.dumps(LETTER)) - len('""'))
    title = LETTER * letters + "x" * rest
    return queued(*first, Entry("last", "mock:last", title), now=now)


def sent(raw: str) -> str:
    session = Session()

    async def once() -> None:
        async with session.linked():
            session.states.heard(raw)
            await session.passes(TICK)

    asyncio.run(once())
    [(_, text)] = session.sent
    return text


def test_a_queue_one_entry_too_long_goes_out_without_its_last() -> None:
    entries = [Entry(f"q{n}", f"mock:{n}", f"Track {n}") for n in range(1001)]
    assert sent(queued(*entries)) == message(queued(*entries[:1000]))

    def playing(now: int, first: int, *others: Entry) -> str:
        song = Entry("q0", "mock:0", LETTER * first, album_title=LETTER * first)
        track = Track("mock:now", LETTER * now, seed_title=LETTER * now)
        return queued(song, *others, now=track)

    kept = entries[1:1000]
    huge_last = playing(1001, 1001, *kept, Entry("last", "mock:1000", LETTER * 175_000))
    assert len(message(huge_last)) >= MIB
    assert sent(huge_last) == message(playing(1001, 1001, *kept))
    huge_track = playing(175_000, 1001, *entries[1:])
    assert sent(huge_track) == message(playing(1000, 1000, *kept))


def test_entries_with_huge_titles_go_out_as_many_as_fit() -> None:
    entries = [Entry(f"q{n}", f"mock:{n}", HUGE) for n in range(1000)]
    text = sent(queued(*entries, now=None))
    fit = len(json.loads(text)["state"]["queue"]["items"])
    assert text == message(queued(*entries[:fit], now=None))
    one_more = message(queued(*entries[: fit + 1], now=None))
    assert len(text.encode()) < MIB <= len(one_more.encode())


def test_only_a_message_too_long_has_the_texts_of_its_songs_cut() -> None:
    entries = [Entry(f"q{n}", f"mock:{n}", f"Track {n}") for n in range(1, 100)]

    def titled(letters: int) -> str:
        text = LETTER * letters
        first = Entry("q0", "mock:now", text, channel=text)
        return queued(first, *entries, now=Track("mock:now", text, channel=text))

    nine_tenths = titled(37_500)
    assert 900_000 < len(message(nine_tenths)) < MIB
    assert sent(nine_tenths) == message(nine_tenths)
    assert sent(titled(175_000)) == message(titled(1000))


def test_at_the_limit_long_texts_are_cut_and_then_the_last_entry_goes() -> None:
    title = LETTER + "x" * 1000
    long, short = Track("mock:now", title), Track("mock:now", title[:1000])
    longest = padded(MIB - 1, ONE, now=long)
    assert sent(longest) == message(longest)
    cut = Entry("last", "mock:last", LETTER * 1000)
    assert sent(padded(MIB, ONE, now=long)) == message(queued(ONE, cut, now=short))

    huge = Entry("huge", "mock:huge", HUGE)
    entries = [huge] * (MIB // (len(queued(ONE, huge)) - len(queued(ONE))) - 1)
    fits = message(padded(MIB - 1, *entries, now=short))
    assert sent(padded(MIB, *entries, now=long)) == fits
    lost_one = message(queued(*entries, now=short))
    assert sent(padded(MIB + 1, *entries, now=long)) == lost_one


@pytest.mark.parametrize("size", [99_000, int(UNOPENED_BYTES)])
def test_a_message_up_to_unopened_bytes_is_not_opened_and_no_byte_changes(
    monkeypatch: pytest.MonkeyPatch, size: int
) -> None:
    raw, loads = padded(size, ONE), Mock(wraps=json.loads)
    monkeypatch.setattr(json, "loads", loads)
    assert (sent(raw), loads.called) == (message(raw), False)
