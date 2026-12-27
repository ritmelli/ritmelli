from threading import Event, Thread, current_thread
from typing import Any
from unittest import mock

import pytest

from ritmelli.ports.raw_mic import windows_mute
from ritmelli.ports.raw_mic.tuning import MUTE_FRESH_S, MUTE_HANG_S, MUTE_POLL_S
from ritmelli.ports.raw_mic.windows_mute import ReadMute, WindowsMute
from ritmelli.ports.raw_mic.windows_mute_test import SlowRead
from ritmelli.ports.raw_mic.windows_mute_test import now as now


@pytest.mark.usefixtures("now")
def test_its_thread_keeps_one_read_until_it_is_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mics = mock.Mock(side_effect=[None, *[mock.Mock(return_value=False)] * 3])
    mute = WindowsMute(mics)
    mute.shut(9)
    held = mute.read_once(None)
    assert (mute.shut(9), mute.shut(7)) == ("unknown_mic", "windows_mute")
    held = mute.read_once(held)
    for reason in ("windows_mute", None, None):
        assert mute.shut(int("2568488199")) == reason
        held = mute.read_once(held)
    assert mics.call_count == 3
    closed, threads = Event(), list[Thread]()

    def read() -> bool:
        threads.append(current_thread())
        if len(threads) == 4:
            closed.set()
        return False

    waits = mock.Mock(side_effect=[False, False, False, True])
    monkeypatch.setattr(closed, "wait", waits)
    monkeypatch.setattr(windows_mute, "Event", lambda: closed)
    mute = WindowsMute(lambda _target: threads.append(current_thread()) or read)
    mute.shut(7)
    mute.keep()
    assert (threads, mute.shut(7)) == ([current_thread()] * 4, None)
    assert waits.mock_calls == [mock.call(MUTE_POLL_S)] * 4
    assert 2 * MUTE_POLL_S <= MUTE_FRESH_S
    assert round(MUTE_POLL_S + 0.05, 6) <= MUTE_FRESH_S


def test_the_close_leaves_a_read_that_never_answers() -> None:
    read = SlowRead(9)
    took = read.closed(lambda _target: read)
    assert 10 * MUTE_POLL_S <= 0.5 <= MUTE_HANG_S <= took < 2
    assert (read.thread.is_alive(), read.thread.daemon) == (True, True)
    assert read.thread.name == "hear"
    read.answered.set()
    read.thread.join(5)
    assert not read.thread.is_alive()


def test_the_close_gives_its_thread_no_more_than_the_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    thread = mock.Mock()
    monkeypatch.setattr(windows_mute, "Thread", thread)
    close = WindowsMute(mock.Mock()).listen()
    close()
    assert thread.return_value.join.mock_calls == [mock.call(MUTE_HANG_S)]


def test_its_thread_goes_to_the_new_microphone_as_the_search_of_the_old_ends() -> None:
    lookup, old, read = SlowRead(9), mock.Mock(return_value=False), SlowRead(9)
    mute = WindowsMute(lambda target: read if target == 9 else lookup() or old)
    mute.shut(7)
    close = mute.listen()
    assert lookup.asked.wait(5)
    mute.shut(9)
    lookup.answered.set()
    assert read.asked.wait(5)
    read.answered.set()
    close()
    assert (old.call_count, read.thread.is_alive()) == (0, False)


def test_a_search_that_ends_after_the_close_starts_no_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(windows_mute, "MUTE_HANG_S", 0.0)
    lookup, read = SlowRead(9), mock.Mock(return_value=False)
    lookup.closed(lambda _target: lookup() or read)
    assert lookup.thread.is_alive()
    lookup.answered.set()
    lookup.thread.join(5)
    assert (lookup.thread.is_alive(), read.call_count) == (False, 0)


@pytest.mark.usefixtures("now")
def test_once_closed_no_call_begins_and_no_look_changes(
    recorded: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    def ends(_target: int) -> ReadMute | None:
        close()
        return finds()

    monkeypatch.setattr(windows_mute, "Thread", mock.Mock())
    read = mock.Mock(return_value=False)
    finds = mock.Mock(side_effect=[OSError("no answer"), None, read])
    for _ in range(3):
        mute_of = mock.Mock(return_value=read)
        mute = WindowsMute(mute_of)
        close = mute.listen()
        mute.shut(263)
        held = mute.read_once(None)
        mute.shut(7)
        mute_of.side_effect = ends
        for _ in range(2):
            assert (mute.read_once(held), mute.shut(263)) == (None, None)
        mute.shut(7)
        assert (mute.read_once(held), mute_of.call_count) == (None, 2)
    mute = WindowsMute(mock.Mock())
    close = mute.listen()
    mute.shut(7)
    leaves = mock.MagicMock()
    leaves.__getitem__.side_effect = (close() or x for x in (7, read))
    assert (mute.read_once(leaves), read.call_count) == (None, 3)
    assert [each["where"] for each in recorded] == ["hear"]
