from dataclasses import dataclass
from pathlib import Path

from ritmelli.kernel import Emit
from ritmelli.kernel.codec import Json
from ritmelli.storage import disk
from ritmelli.storage.effects import SaveTurned


@dataclass
class Saves:
    """The saves of one file. The app hears of the first that fails and of the next that
    works, and of none between them."""

    path: Path
    failing: bool = False

    def write(self, data: Json, emit: Emit, /) -> None:
        failing = True
        try:
            disk.write(self.path, data)
            failing = False
        finally:
            if failing != self.failing:
                self.failing = failing
                emit(SaveTurned("/".join(self.path.parts[-2:]), failing))
