"""The installation code: 32 random hex digits that tell the errors of one PC from those
of another, and nothing of the person. It exists only while the person says yes."""

import re
import uuid
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.reports.consent import agreed
from ritmelli.storage import disk

HEX = re.compile(r"[0-9a-f]{32}")


class Code(NamedTuple):
    id: str
    since: datetime


def _kept(path: Path, /) -> Code | None:
    code: Code | None = None
    match disk.read(path):
        case {"id": str(id_), "since": float(since)} if HEX.fullmatch(id_):
            with suppress(OverflowError, OSError, ValueError):
                code = Code(id_, datetime.fromtimestamp(since, UTC))
        case _:
            pass
    return code


class Installation:
    def __init__(self, folder: Path, /) -> None:
        self._path = folder / "installation.json"
        self._code = _kept(self._path)

    @property
    def id(self) -> str | None:
        code = self._code
        return code and code.id

    @property
    def since(self) -> datetime | None:
        code = self._code
        return code and code.since

    def draw(self) -> None:
        """Another code at each yes, so nothing joins what left before a no to what
        leaves after it. A disk that refuses the code leaves none."""
        self.forget()
        code = Code(uuid.uuid4().hex, datetime.now(UTC))
        with suppress(OSError):
            disk.write(self._path, {"id": code.id, "since": code.since.timestamp()})
            self._code = code

    def forget(self) -> None:
        """The code of now is gone at once, also when the disk refuses to delete it."""
        self._code = None
        with suppress(OSError):
            self._path.unlink()

    def may(self, telemetry: TelemetryState, shown: str | None, /) -> bool:
        """Whether a report may leave with nobody asking for it. shown is the version of
        the usage text the app shows."""
        return self._code is not None and agreed(telemetry, shown)
