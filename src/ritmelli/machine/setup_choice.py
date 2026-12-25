"""The answer a person gave on the usage page of a setup up to v0.7.0, which the setup
left in HKLM."""

import contextlib
import sys

from ritmelli.machine.installed import USAGE_CHOICE, USAGE_KEY, USAGE_TEXT_VERSION


def refusal() -> str | None:
    """The version of the usage text the person refused there, or None with no refusal.
    A setup older than v0.7.0 left no version: its page had the first text."""
    if sys.platform != "win32":
        return None
    import winreg

    choice: object = None
    text_version: object = 1
    with (
        contextlib.suppress(OSError),
        winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, USAGE_KEY) as key,
    ):
        choice = winreg.QueryValueEx(key, USAGE_CHOICE)[0]
        text_version = winreg.QueryValueEx(key, USAGE_TEXT_VERSION)[0]
    return str(text_version) if choice == 0 else None
