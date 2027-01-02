"""The installation code: 32 random hex digits that tell the errors of one PC from those
of another, and nothing of the person. It exists only while the person says yes."""

import os
import re
import uuid
from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.kernel.codec import Json
from ritmelli.reports.consent import agreed, sends
from ritmelli.reports.report import Report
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

    def draw(self, may: Callable[[], bool]) -> None:
        """Another code at each yes, so nothing joins what left before a no to what
        leaves after it. A disk that refuses the code leaves none."""
        self.forget()
        if not may():
            return
        code = Code(uuid.uuid4().hex, datetime.now(UTC))
        with suppress(OSError):
            disk.write(self._path, {"id": code.id, "since": code.since.timestamp()})
            self._code = code

    def forget(self) -> bool:
        """The code of now is gone at once, also when the disk refuses to delete it. It
        gives whether the code left the disk too."""
        self._code = None
        try:
            os.truncate(self._path, 0)
            left = True
        except OSError as error:
            left = isinstance(error, FileNotFoundError)
        with suppress(OSError):
            self._path.unlink()
            left = True
        return left

    def may(self, telemetry: TelemetryState, shown: str | None, /) -> bool:
        """Whether a report may leave with nobody asking for it. shown is the version of
        the usage text the app shows."""
        return self._code is not None and agreed(telemetry, shown)

    def may_wait(self, report: dict[str, Json], /) -> bool:
        """Whether this report may still go to the queue. One with a code needs it to be
        the code of now. One with none goes only when a person asked for it: a no came
        while the app made any other."""
        code = report["installation"]
        return code == self.id if code else report["by_person"] is True

    def may_leave(
        self, report: Report, telemetry: TelemetryState, shown: str | None, /
    ) -> bool:
        """Whether this report may leave now. One with a code needs it to be the code of
        now, so a no takes back all that carry one. One with no code leaves only when a
        person asked for it."""
        if report.by_person and report.installation is None:
            return sends(shown)
        asked = report.by_person and telemetry.choice == "on" and sends(shown)
        allowed = asked or self.may(telemetry, shown)
        return allowed and report.installation == self.id
