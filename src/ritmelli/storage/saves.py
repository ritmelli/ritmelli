from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from ritmelli.kernel import Emit
from ritmelli.kernel.codec import Json
from ritmelli.storage import disk
from ritmelli.storage.effects import SaveTurned


@dataclass
class Saves:
    """The saves of one file. The app hears of the first that leaves a change unsaved,
    and of the next that leaves none. kept is what a start gets from the file as it is,
    so a save of the same leaves none, even as it fails."""

    path: Path
    kept: Mapping[str, object]
    unsaved: bool = False

    def write(self, data: Json, gets: Mapping[str, object], emit: Emit, /) -> None:
        """gets is what a start gets from data, in a mapping that no one changes."""
        unsaved = gets != self.kept
        try:
            disk.write(self.path, data)
            self.kept, unsaved = gets, False
        finally:
            if unsaved != self.unsaved:
                self.unsaved = unsaved
                emit(SaveTurned("/".join(self.path.parts[-2:]), unsaved))
