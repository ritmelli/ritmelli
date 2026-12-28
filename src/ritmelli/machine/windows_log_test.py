import ctypes
import os
import secrets
import sys
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from threading import Event
from typing import Any, override
from unittest.mock import Mock

import pytest

from ritmelli.machine.aftermath.readers import Stopped
from ritmelli.machine.protected_folder_test import SY
from ritmelli.machine.windows_log import Logged, events

AT = datetime(2026, 12, 26, 5, 40, 0, 123456, UTC).timestamp()
QUERY = "*[System[Provider[@Name='Application Error'] and EventID=1000]]"
RESULTS = 1 << 40
WINDOWS_RUNNER = sys.platform == "win32" and os.getenv("GITHUB_ACTIONS") == "true"


def xml(record: int, texts: str = "", account: str = "") -> str:
    return (
        "<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'><System>"
        "<Provider Name='Application Error'/><EventID Qualifiers='0'>1000</EventID>"
        "<TimeCreated SystemTime='2026-12-26T05:40:00.1234567Z'/>"
        f"<EventRecordID>{record}</EventRecordID><Security{account}/></System>"
        f"<EventData>{texts}</EventData></Event>"
    )


class Wevtapi:
    """Events oldest first. None fails the second render call."""

    size_error = 122

    def __init__(self, *told: str | None, refuses: int = 0, ends: int = 259) -> None:
        self.told, self.left = dict(enumerate(told, 1)), list[int]()
        self.error, self.ends, self.open = refuses, ends, set[int]()

        def query(session: None, path: str, asked: str, flags: int) -> int | None:
            assert (path, asked, flags & 0x3) == ("Application", QUERY, 0x1)
            assert vars(query) == {"restype": ctypes.c_void_p}
            self.left = sorted(self.told, reverse=not flags & 0x200)
            self.open |= set() if refuses else {RESULTS}
            return None if refuses else RESULTS

        self.EvtQuery = query

    def EvtNext(
        self, results: Any, room: int, event: Any, ms: int, flags: int, count: Any
    ) -> bool:
        assert (results.value, room, flags) == (RESULTS, 1, 0) and 0 < ms < 0xFFFFFFFF
        self.error, more = self.ends, bool(self.left)
        if more:
            event.contents.value = self.left.pop()
            self.open.add(event.contents.value)
        count.contents.value = more
        return more

    def EvtRender(
        self, _: None, event: Any, flags: int, room: Any, text: Any, used: Any, n: Any
    ) -> bool:
        assert (flags, 2 * len(text or "")) == (1, getattr(room, "value", room))
        told = self.told[event.value]
        used.contents.value, n.contents.value = 2 * len(told or "") + 2, 0
        if told is None or text is None or room.value < used.contents.value:
            self.error = self.size_error if text is None else 5
            return False
        text.value = told
        return True

    def EvtClose(self, handle: Any) -> None:
        self.open.remove(handle.value)


def read(log: Wevtapi, stopped: Event | None = None) -> Iterator[Logged]:
    load = Mock(return_value=log)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(sys, "platform", "win32")
        patch.setattr(ctypes, "WinDLL", load, raising=False)
        patch.setattr(ctypes, "WinError", OSError, raising=False)
        patch.setattr(ctypes, "get_last_error", lambda: log.error, raising=False)
        try:
            yield from events("Application Error", 1000, stopped or Event())
        finally:
            assert not log.open
            load.assert_called_once_with("wevtapi", use_last_error=True)


def test_an_event_reads_the_same_with_names_for_its_texts_and_with_none() -> None:
    texts = ("ritmelli.exe", "", "Descrição &lt;&amp;&gt;")
    bare = "".join(f"<Data>{each}</Data>" for each in texts)
    named = "".join(f"<Data Name='A{n}'>{each}</Data>" for n, each in enumerate(texts))
    log = Wevtapi(xml(7, bare), xml(8, named, f" UserID='{SY}'"))
    told = ("ritmelli.exe", "", "Descrição <&>")
    assert list(read(log)) == [Logged(8, AT, SY, told), Logged(7, AT, None, told)]


def test_an_event_out_of_form_keeps_no_other_from_being_read() -> None:
    lacking = [xml(3).replace(key, "Other") for key in ("SystemTime", "EventRecordID")]
    found = read(Wevtapi(xml(1), xml(2, "<Data>\x01</Data>"), *lacking, xml(9)))
    assert [each.record for each in found] == [9, 1]


def test_each_event_yields_to_the_sound_and_stops_if_the_app_closes() -> None:
    waits = list[bool]()

    class Closing(Event):
        @override
        def wait(self, timeout: float | None = None) -> bool:
            waits.append(timeout is not None and 0 < timeout < 0.01)
            return len(waits) == 2

    log = Wevtapi(xml(1), xml(2), "torn", xml(4))
    with pytest.raises(Stopped):
        list(read(log, Closing()))
    assert (waits, log.left) == ([True, True], [1, 2])


def test_an_error_of_windows_is_no_end_of_the_log() -> None:
    sizing = Wevtapi(xml(1))
    sizing.size_error = 13
    query, end = Wevtapi(xml(1), refuses=5), Wevtapi(xml(1), ends=1460)
    for log in (query, end, sizing, Wevtapi(None)):
        with pytest.raises(OSError) as error:
            list(read(log))
        assert error.value.args == (log.error,)


def test_a_pc_with_no_windows_has_no_event(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(ctypes, "WinDLL", None, raising=False)
    assert list(events("Application Error", 1000, Event())) == []


@pytest.mark.timeout(20)
@pytest.mark.skipif(not WINDOWS_RUNNER, reason="leaves three events in the Windows log")
def test_the_log_of_a_real_windows_gives_what_a_program_wrote() -> None:
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    advapi.RegisterEventSourceW.restype = ctypes.c_void_p
    name, texts = f"ritmelli-test-{secrets.token_hex(8)}", ("ritmelli.exe", "", "é <&>")
    began = time.time()
    strings = (ctypes.c_wchar_p * len(texts))(*texts)
    source = ctypes.c_void_p(advapi.RegisterEventSourceW(None, name))
    assert source
    try:
        for number in (1000, 1000, 1001):
            told = (source, 1, 0, number, None, len(texts), 0, strings, None)
            assert advapi.ReportEventW(*told)
    finally:
        advapi.DeregisterEventSource(source)
    found = list[Logged]()
    while len(found) < 2:
        time.sleep(0.1)
        found = list(events(name, 1000, Event()))
    newest, oldest = found
    assert newest.record > oldest.record
    assert [(each.account, each.texts) for each in found] == [(None, texts)] * 2
    assert began - 1 < oldest.at <= newest.at < time.time() + 1
