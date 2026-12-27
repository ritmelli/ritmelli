from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from ritmelli.kernel import Emit
from ritmelli.kernel.codec import Json
from ritmelli.storage import disk
from ritmelli.storage.effects import SaveTurned


@dataclass
class Saves:
    """The saves of one file. They tell the first that leaves a change unsaved and the
    next that leaves none. A start gets kept from the file, and gets from data."""

    path: Path
    kept: object
    unsaved: bool = False

    def write(self, data: Json, gets: object, emit: Emit, /) -> None:
        with self.saving(gets, emit):
            disk.write(self.path, data)

    @contextmanager
    def saving(self, gets: object, emit: Emit, /) -> Generator[None]:
        unsaved = gets != self.kept
        try:
            yield
            self.kept, unsaved = gets, False
        finally:
            if unsaved != self.unsaved:
                self.unsaved = unsaved
                emit(SaveTurned("/".join(self.path.parts[-2:]), unsaved))
