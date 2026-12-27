import ctypes
import os
import secrets
import sys
import time
from collections import Counter
from threading import Event
from typing import Any

import pytest

from ritmelli.machine import windows_log
from ritmelli.machine.windows_log import Logged, events

pytestmark = [
    pytest.mark.timeout(120),
    pytest.mark.skipif(
        sys.platform != "win32" or os.environ.get("GITHUB_ACTIONS") != "true",
        reason="leaves three events in the log of the PC",
    ),
]


class Heard:
    """The real wevtapi.dll, and what each call of EvtRender gave: whether it had a buffer,
    its answer, its error and whether the size it told is past zero."""

    def __init__(self) -> None:
        self.api = ctypes.WinDLL("wevtapi", use_last_error=True)
        self.calls = list[tuple[str, int, int, bool]]()

    def __getattr__(self, name: str) -> Any:
        return getattr(self.api, name)

    def EvtRender(self, _: None, event: Any, flags: int, room: Any, text: Any, *told: Any) -> int:
        answer = self.api.EvtRender(None, event, flags, room, text, *told)
        error = ctypes.get_last_error()
        which = "size" if text is None else "text"
        self.calls.append((which, answer, error, told[0].contents.value > 0))
        return answer


def test_the_log_of_a_real_windows_gives_what_a_program_wrote(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    advapi.RegisterEventSourceW.restype = ctypes.c_void_p
    name, texts = f"ritmelli-test-{secrets.token_hex(8)}", ("ritmelli.exe", "", "é <&>")
    began = time.time()
    source = ctypes.c_void_p(advapi.RegisterEventSourceW(None, name))
    strings = (ctypes.c_wchar_p * len(texts))(*texts)
    for number in (1000, 1000, 1001):
        told = (source, 1, 0, number, None, len(texts), 0, strings, None)
        assert advapi.ReportEventW(*told)
    advapi.DeregisterEventSource(source)
    found = list[Logged]()
    while len(found) < 2:
        time.sleep(0.1)
        found = list(events(name, 1000, Event()))
    newest, oldest = found
    assert newest.record > oldest.record
    assert [each.texts for each in found] == [texts] * 2
    assert began - 1 < oldest.at <= newest.at < time.time() + 1
    heard = Heard()
    monkeypatch.setattr(ctypes, "WinDLL", lambda *_, **__: heard)
    assert list(events(name, 1000, Event())) == found
    with capsys.disabled():
        print("\nREAL two events, each call (which, answer, error, size > 0):", heard.calls)
    assert [each[:2] for each in heard.calls] == [("size", 0), ("text", 1)] * 2
    assert [each[2] for each in heard.calls[::2]] == [122, 122]


def test_every_event_of_the_log_is_written_in_two_calls(
    capsys: pytest.CaptureFixture[str],
) -> None:
    heard = Heard()
    heard.api.EvtQuery.restype = ctypes.c_void_p
    logged = Counter[str]()
    for log in ("Application", "System"):
        results = ctypes.c_void_p(heard.api.EvtQuery(None, log, "*", 0x201))
        event, count = ctypes.c_void_p(), ctypes.c_ulong()
        began = time.time()
        while time.time() - began < 25 and heard.api.EvtNext(
            results, 1, ctypes.byref(event), 30_000, 0, ctypes.byref(count)
        ):
            text = windows_log._rendered(heard, event)
            logged[log] += text.startswith("<Event ") and text.endswith("</Event>")
            heard.api.EvtClose(event)
        heard.api.EvtClose(results)
    with capsys.disabled():
        print("\nREAL events written whole:", dict(logged))
        for each, times in Counter(heard.calls).items():
            print("REAL", *each, "times", times)
    assert {(which, answer) for which, answer, _, _ in heard.calls} == {("size", 0), ("text", 1)}
    assert 2 * sum(logged.values()) == len(heard.calls) > 0


def test_a_real_refusal_is_an_error(capsys: pytest.CaptureFixture[str]) -> None:
    heard = Heard()
    heard.api.EvtQuery.restype = ctypes.c_void_p
    results = ctypes.c_void_p(heard.api.EvtQuery(None, "Application", "*", 0x201))
    raised = list[str]()
    for wrong in (ctypes.c_void_p(), results):
        ctypes.set_last_error(122)
        with pytest.raises(OSError) as error:
            windows_log._rendered(heard, wrong)
        raised.append(f"{type(error.value).__name__} {error.value.winerror}")
    heard.api.EvtClose(results)
    with capsys.disabled():
        print("\nREAL refusals, no event and a handle of another kind:", heard.calls, raised)
