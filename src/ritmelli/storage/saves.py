import math
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ritmelli.kernel import Emit
from ritmelli.storage import disk
from ritmelli.storage.effects import SaveTurned


@dataclass
class Saves[Start]:
    """The saves of one file. They tell the first that leaves a change unsaved and the
    next that leaves none. A start gets kept from the file of now, and gets from the one
    that the save makes. made can read the file and set kept again. wait and before are
    the ones of disk.rewrite."""

    path: Path
    kept: Start
    wait: float = math.inf
    unsaved: bool = False

    def write(
        self,
        made: Callable[[], bytes],
        gets: Callable[[], Start],
        emit: Emit,
        before: Callable[[], object] = lambda: None,
        /,
    ) -> None:
        try:
            disk.rewrite(self.path, made, self.wait, before)
            self.kept = gets()
        finally:
            unsaved = gets() != self.kept
            if unsaved != self.unsaved:
                self.unsaved = unsaved
                emit(SaveTurned("/".join(self.path.parts[-2:]), unsaved))
