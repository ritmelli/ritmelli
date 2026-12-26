"""The answer about usage data and error reports that a setup left in HKLM."""

import contextlib
import sys
from datetime import datetime
from typing import NamedTuple

from ritmelli.machine.installed import USAGE_CHOICE, USAGE_KEY, USAGE_TEXT_VERSION

ANSWERED_AT = "MetricasQuando"


class Refusal(NamedTuple):
    """text is the version of the usage text the person refused, and at is when, or None
    when the setup left no time that can be read."""

    text: str
    at: datetime | None


def refusal() -> Refusal | None:
    """The refusal of the person there, or None. A setup of v0.5.0 to v0.7.0 left no
    time, and one before v0.7.0 no version either: its page had the first text. The time
    is the local one of the PC."""
    if sys.platform != "win32":
        return None
    import winreg

    choice: object = None
    text_version: object = 1
    at: datetime | None = None
    with (
        contextlib.suppress(OSError, ValueError),
        winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, USAGE_KEY) as key,
    ):
        choice = winreg.QueryValueEx(key, USAGE_CHOICE)[0]
        text_version = winreg.QueryValueEx(key, USAGE_TEXT_VERSION)[0]
        written = str(winreg.QueryValueEx(key, ANSWERED_AT)[0])
        at = datetime.strptime(written, "%Y-%m-%d %H:%M:%S").astimezone()
    return Refusal(str(text_version), at) if choice == 0 else None
