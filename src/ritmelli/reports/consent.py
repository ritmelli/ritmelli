"""Whether the person lets the usage data and the error reports go out."""

import tomllib
from contextlib import suppress
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.machine.setup_choice import Refusal

SENDING = 3
TEXTS = Path("src", "pieces", "usage", "texts.toml")


def text(page: Path, /) -> str | None:
    """The version of the usage text that the page in this folder shows in both
    languages, or None when the two do not say the same one."""
    version: str | None = None
    with suppress(OSError, ValueError):
        match tomllib.loads((page / TEXTS).read_bytes().decode()):
            case {"usage.version": {"en": str(en), "pt": str(pt)}} if en == pt:
                version = en
            case _:
                pass
    return version


def sends(version: str | None, /) -> bool:
    """Whether this version of the usage text says that the reports go out."""
    return version is not None and version.isdecimal() and int(version) >= SENDING


def agreed(telemetry: TelemetryState, shown: str | None, /) -> bool:
    """Whether the person said yes to the usage text the app shows, and that text says
    that the reports go out."""
    same = telemetry.text_version == shown
    return telemetry.choice == "on" and same and sends(shown)


def started(
    telemetry: TelemetryState,
    refused: Refusal | None,
    shown: str | None,
    since: datetime | None,
    /,
) -> TelemetryState:
    """The choice the app opens with. shown is the version of the usage text the app
    shows, or None from the source, where no yes draws an installation code. since is
    when that code was drawn, None with no code.

    A refusal in the setup counts while the app has no answer. One of a text that says
    that the reports go out also counts over a yes in the app, unless that yes was to
    such a text too, still has its code and is not older. A yes that lost its code asks
    again."""
    if refused is not None:
        later = since is None or (refused.at is not None and refused.at > since)
        over = later or not sends(telemetry.text_version)
        if telemetry.choice is None or (sends(refused.text) and over):
            return replace(telemetry, choice="off", text_version=refused.text)
    if since is None and agreed(telemetry, shown):
        return replace(telemetry, choice=None, text_version=None)
    return telemetry
