"""The event log of Windows, where each program that crashes leaves an event. No program
is opened to read it: opening one can leave a gap in the sound."""

import contextlib
import ctypes
import sys
from collections.abc import Generator
from datetime import datetime
from threading import Event
from typing import NamedTuple
from xml.etree import ElementTree

from ritmelli.machine.aftermath.readers import PAUSE_S, Stopped

QUERY_LOG_NEWEST_FIRST = 0x201
RENDER_XML = 1
ERROR_INSUFFICIENT_BUFFER = 122
ERROR_NO_MORE_ITEMS = 259
ANSWER_MS = 30_000


class Logged(NamedTuple):
    """One Windows event: its number in the log, its time in seconds, the account of the
    program when Windows tells it, and its texts in order. Windows 11 names each text
    and Windows 10 may not, so their order is all there is to go by."""

    record: int
    at: float
    account: str | None
    texts: tuple[str, ...]


def _logged(xml: str, /) -> Logged | None:
    """None for one out of form, such as a text with a character that XML refuses."""
    logged = None
    with contextlib.suppress(ElementTree.ParseError, KeyError, ValueError):
        root = ElementTree.fromstring(xml)
        system = root.iterfind("{*}System/*")
        told = {name: text for each in system for name, text in each.items()}
        logged = Logged(
            int(root.findtext("{*}System/{*}EventRecordID", "")),
            datetime.fromisoformat(told["SystemTime"]).timestamp(),
            told.get("UserID"),
            tuple(each.text or "" for each in root.iterfind("{*}EventData/{*}Data")),
        )
    return logged


def _rendered(api: ctypes.CDLL, event: ctypes.c_void_p, /) -> str:
    """Only the size probe may fail, and only for lack of buffer space."""
    size, count = ctypes.c_ulong(), ctypes.c_ulong()
    told = (ctypes.pointer(size), ctypes.pointer(count))
    result = api.EvtRender(None, event, RENDER_XML, 0, None, *told)
    error = ctypes.get_last_error()
    if (result, error) != (0, ERROR_INSUFFICIENT_BUFFER):
        raise ctypes.WinError(error)
    text = ctypes.create_unicode_buffer(size.value // 2)
    if not api.EvtRender(None, event, RENDER_XML, size, text, *told):
        raise ctypes.WinError(ctypes.get_last_error())
    return text.value


def events(source: str, number: int, stopped: Event, /) -> Generator[Logged]:
    """What a source logged under a number, the newest first, with a pause after each
    one, so the sound goes on. One out of form is left out."""
    if sys.platform != "win32":
        return
    api = ctypes.WinDLL("wevtapi", use_last_error=True)
    api.EvtQuery.restype = ctypes.c_void_p
    query = f"*[System[Provider[@Name='{source}'] and EventID={number}]]"
    found = api.EvtQuery(None, "Application", query, QUERY_LOG_NEWEST_FIRST)
    if not found:
        raise ctypes.WinError(ctypes.get_last_error())
    results, event, count = ctypes.c_void_p(found), ctypes.c_void_p(), ctypes.c_ulong()
    into = (ctypes.pointer(event), ANSWER_MS, 0, ctypes.pointer(count))
    try:
        while api.EvtNext(results, 1, *into):
            try:
                logged = _logged(_rendered(api, event))
            finally:
                api.EvtClose(event)
            if logged is not None:
                yield logged
            if stopped.wait(PAUSE_S):
                raise Stopped
        if (error := ctypes.get_last_error()) != ERROR_NO_MORE_ITEMS:
            raise ctypes.WinError(error)
    finally:
        api.EvtClose(results)
