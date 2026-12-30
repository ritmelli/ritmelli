from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ritmelli.kernel import Emit
from ritmelli.kernel.codec import Json
from ritmelli.storage import disk
from ritmelli.storage.effects import SaveTurned


@dataclass
class Saves:
    """The saves of one file. They tell the first that leaves a change unsaved and the
    next that leaves none. A start gets kept from the file, and gets from what made
    gives."""

    path: Path
    kept: object
    unsaved: bool = False

    def write(self, made: Callable[[], Json], gets: object, emit: Emit, /) -> None:
        unsaved = gets != self.kept
        try:
            disk.rewrite(self.path, lambda: disk.encoded(made()))
            self.kept, unsaved = gets, False
        finally:
            if unsaved != self.unsaved:
                self.unsaved = unsaved
                emit(SaveTurned("/".join(self.path.parts[-2:]), unsaved))
